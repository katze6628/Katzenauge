"""Web steps: searching with the user's search service, and reading public pages."""

import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

from ..files import text as reading
from ..files.isolate import read_file
from ..identifiers import Identifier, NotUsable, parse
from ..net import SourceError, own_service_json
from .base import Context, EntityRef, Event, Finding, RelationRef, Result, Step, shorten
from .documents import mentions_of

BRAVE = "https://api.search.brave.com/res/v1/web/search"
RESULTS = 10
READ_FIRST = 3
SKIP = {
    "script",
    "style",
    "noscript",
    "template",
    "svg",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
    "button",
}
BLOCK = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "blockquote"}


class PageParser(HTMLParser):
    """Collects the readable text, title, details and links of a page. Nothing on it is run."""

    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base, self.title, self.language = base, "", ""
        self.meta: dict[str, str] = {}
        self.links: list[str] = []
        self.parts: list[str] = []
        self._skip = 0
        self._title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in attrs}
        if tag == "html":
            self.language = values.get("lang", "")[:2].lower()
        elif tag == "meta":
            key = (values.get("name") or values.get("property") or values.get("itemprop") or "").lower()
            if key and values.get("content"):
                self.meta.setdefault(key, values["content"][:500])
        elif tag == "link" and values.get("rel", "").lower() == "canonical" and values.get("href"):
            self.meta.setdefault("canonical", urljoin(self.base, values["href"]))
        elif tag == "a" and values.get("href", "").startswith(("http", "/")):
            self.links.append(urljoin(self.base, values["href"]))
        self._skip += tag in SKIP
        self._title |= tag == "title"
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP and self._skip:
            self._skip -= 1
        self._title &= tag != "title"
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        joined = re.sub(r"[ \t\r\f\v]+", " ", "".join(self.parts))
        return re.sub(r"\n\s*\n+", "\n\n", joined).strip()


def _day(value: str | None) -> str | None:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", value or "")
    return match[0] if match else None


async def read_page(ctx: Context, url: str) -> Result:
    final, kind, body = await ctx.http.get_page(url)
    host = urlsplit(final).hostname or ""
    page = EntityRef(type="url", value=final[:255])
    site = EntityRef(type="domain", value=host)
    source = f"The page {final}"
    details: dict[str, str] = {}
    events: list[Event] = []
    links: list[str] = []
    if kind == "application/pdf" or body.startswith(b"%PDF-"):
        folder = ctx.store().page_path(final).with_suffix(".d")
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        (folder / "page.pdf").write_bytes(body)
        info = (await read_file("document", folder / "page.pdf", folder))["info"]
        text = (folder / "text.txt").read_text(encoding="utf-8")
        title, language, what = info.get("title") or final.rsplit("/", 1)[-1], None, "PDF document"
        details = {k.replace("_", " ").capitalize(): str(v) for k, v in info.items()}
    elif kind in {"text/html", "application/xhtml+xml"} or kind == "":
        parser = PageParser(final)
        parser.feed(body.decode("utf-8", errors="replace"))
        text, title, language, what = parser.text(), parser.title.strip(), parser.language, "page"
        meta = parser.meta
        for label, keys in (
            ("Description", ("description", "og:description")),
            ("Author", ("author", "article:author")),
            ("Site", ("og:site_name",)),
            ("Published", ("article:published_time", "datepublished", "date")),
            ("Changed", ("article:modified_time", "datemodified")),
            ("Canonical address", ("canonical",)),
        ):
            if value := next((meta[k] for k in keys if meta.get(k)), None):
                details[label] = value
        for label, what_happened in (("Published", "was published"), ("Changed", "was last changed")):
            if day := _day(details.get(label)):
                events.append(
                    Event(date=day, label=f"The page “{(title or final)[:80]}” {what_happened}, as it says")
                )
        links = parser.links
    elif kind == "text/plain":
        text, title, language, what = body.decode("utf-8", errors="replace"), final, None, "text file"
    else:
        raise SourceError(
            f"This address leads to a {kind or 'unknown'} file, which Katzenauge does not read."
        )
    ctx.store().save_page(final, text)
    code = language if language in reading.LANGUAGES else reading.language(text)
    words = len(reading.words(text))
    describe = f"The {what} “{(title or final)[:150]}” on {host} has about {words:,} words"
    findings = [
        Finding(
            topic="page",
            statement=describe + (f" in {reading.LANGUAGES[code]}." if code else "."),
            meaning="Pages say what their authors want. Dates and authors shown on a page are not checked facts.",
            nature="observed",
            confidence="high",
            reliability="medium",
            source_name=source,
            source_url=final,
            method="Page reading",
            entities=[page, site],
            events=events,
            relations=[RelationRef(source=page, type="hosted_on", target=site)],
            excerpt=shorten(
                "\n".join([f"Address: {final}", *(f"{k}: {v}" for k, v in details.items()), "", text[:2500]])
            ),
        )
    ]
    if words_found := reading.keywords(text, code):
        findings.append(
            Finding(
                topic="content",
                statement=f"Frequent words on {final[:120]}: {', '.join(words_found)}.",
                meaning="Words that appear often hint at what the page is about.",
                nature="observed",
                confidence="medium",
                reliability="high",
                source_name=source,
                source_url=final,
                method="Word count",
                excerpt=", ".join(words_found),
                entities=[page],
            )
        )
    findings += [
        f.model_copy(update={"source_url": final}) for f in mentions_of(page, final[:120], text, source, host)
    ]
    if found := reading.dates(text):
        findings.append(
            Finding(
                topic="dates",
                statement=f"{final[:120]} mentions {len(found)} {'date' if len(found) == 1 else 'dates'}.",
                meaning="Dates show when things described on the page happened, as the page says.",
                nature="observed",
                confidence="medium",
                reliability="medium",
                source_name=source,
                source_url=final,
                method="Date search by fixed rules",
                entities=[page],
                excerpt=shorten("\n".join(f"{when}: {context}" for when, context in found)),
                events=[Event(date=when, label=f"On {host}: “{context[:160]}”") for when, context in found],
            )
        )
    others = sorted({h for link in links if (h := (urlsplit(link).hostname or "").lower()) and h != host})
    others = [o for o in others if _public(o)][:30]
    if others:
        targets = [EntityRef(type="domain", value=o) for o in others]
        findings.append(
            Finding(
                topic="links",
                statement=f"The page links to {len(others)} other {'website' if len(others) == 1 else 'websites'}: "
                f"{', '.join(others[:6])}{' and more' if len(others) > 6 else ''}.",
                meaning="Links show what a page refers to, such as partners, sources or advertising. A link alone is "
                "not a connection between the owners.",
                nature="observed",
                confidence="high",
                reliability="high",
                source_name=source,
                source_url=final,
                method="Link reading",
                excerpt="\n".join(others),
                entities=[page, *targets],
                relations=[RelationRef(source=page, type="links_to", target=t) for t in targets],
            )
        )
    return Result(findings=findings, note=None if text.strip() else "The page has no readable text.")


def _public(host: str) -> bool:
    try:
        return parse(host).type == "domain"
    except NotUsable:
        return False


async def _search(ctx: Context, query: str) -> tuple[list[dict[str, str]], str, str]:
    """Results, the source's name and an address that repeats the search."""
    keys = ctx.keys
    if keys.searxng_url:
        data: Any = await own_service_json(f"{keys.searxng_url}/search", {"q": query, "format": "json"})
        items = data.get("results") if isinstance(data, dict) else None
        results = [
            {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")}
            for r in items or []
            if isinstance(r, dict)
        ]
        return results, "SearXNG (your search service)", f"{keys.searxng_url}/search?q={query}"
    if keys.brave_key:
        data = await ctx.http.get_json(
            BRAVE, [("q", query), ("count", str(RESULTS))], {"X-Subscription-Token": keys.brave_key}
        )
        items = (data.get("web") or {}).get("results") if isinstance(data, dict) else None
        results = [
            {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("description", "")}
            for r in items or []
            if isinstance(r, dict)
        ]
        return results, "Brave Search", f"https://search.brave.com/search?q={query}"
    raise SourceError("No search service is set up. Add one under Settings, Outside services.")


def _strip(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]{0,200}>", "", str(text))).strip()


async def _search_result(ctx: Context, query: str, label: str, read: int) -> Result:
    results, source, link = await _search(ctx, query)
    pages: list[tuple[dict[str, str], Identifier]] = []
    for result in results:
        try:
            target = parse(str(result["url"]))
        except NotUsable:
            continue
        if target.type in {"page", "domain"} and len(pages) < RESULTS:
            if target.type == "domain":
                target = Identifier(type="page", value=f"https://{target.value}/")
            pages.append((result, target))
    if not pages:
        return Result(note=f"{label} found nothing.")
    entities = [EntityRef(type="url", value=t.value[:255]) for _, t in pages]
    lines = [
        f"{i}. {_strip(r['title'])[:150]}\n   {t.value}\n   {_strip(r['snippet'])[:300]}"
        for i, (r, t) in enumerate(pages, 1)
    ]
    hosts = [urlsplit(t.value).hostname or "" for _, t in pages]
    return Result(
        findings=[
            Finding(
                topic="search",
                statement=f"{label} found {len(pages)} results, from {', '.join(dict.fromkeys(hosts[:5]))}"
                + (" and more." if len(set(hosts)) > 5 else "."),
                meaning="Search results show what is public and easy to find. Their order depends on the search "
                "service, not on how reliable a page is.",
                nature="reported",
                confidence="medium",
                reliability="medium",
                source_name=source,
                source_url=link,
                method="Web search",
                excerpt=shorten("\n".join(lines)),
                entities=entities,
            )
        ],
        follow_ups=[t for _, t in pages[:read]],
        note=f"The first {read} results will be read, within your limits." if read else None,
    )


async def search(ctx: Context, query: str) -> Result:
    return await _search_result(ctx, query, f"A search for “{query}”", READ_FIRST)


async def find_documents(ctx: Context, query: str) -> Result:
    return await _search_result(
        ctx, f"{query} filetype:pdf", f"A search for PDF documents about “{query}”", READ_FIRST
    )


STEPS = [
    Step(
        "web.search",
        "web",
        "search",
        "Search the web",
        "your search service",
        search,
        quick=True,
        needs_key="search",
    ),
    Step(
        "web.documents",
        "web",
        "search",
        "Search for public PDF documents",
        "your search service",
        find_documents,
        needs_key="search",
    ),
    Step(
        "web.page",
        "web",
        "page",
        "Read the page",
        "the website itself",
        read_page,
        quick=True,
        timeout_seconds=600,
    ),
]
