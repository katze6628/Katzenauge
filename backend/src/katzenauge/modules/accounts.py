"""Username steps: public accounts with that name, common variations, and public mentions.

Only public profile data from official interfaces is read. Location, employer and email address are
left out on purpose, even when a profile shows them. A matching name never proves that two accounts
belong to the same person.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit

from ..identifiers import NotUsable, parse
from ..net import NotFound, SourceError
from .base import Context, EntityRef, Event, Finding, RelationRef, Result, Step, shorten
from .web import _search_result, _strip

Profile = dict[str, Any]


def _date(value: Any) -> str | None:
    if isinstance(value, (int, float)) and value > 0:
        seconds = value / 1000 if value > 10**11 else value
        return datetime.fromtimestamp(seconds, UTC).date().isoformat()
    match = re.match(r"(\d{4}-\d{2}-\d{2})", str(value or ""))
    return match[1] if match else None


@dataclass(frozen=True)
class Platform:
    name: str
    api: str
    #: Turns the answer into public profile fields, or None when there is no such account.
    read: Callable[[Any, str], Profile | None]


def _github(data: Any, _: str) -> Profile | None:
    return {
        "Name shown": data.get("name"),
        "About": data.get("bio"),
        "Website": data.get("blog"),
        "Joined": _date(data.get("created_at")),
        "Public projects": data.get("public_repos"),
        "Followers": data.get("followers"),
        "Profile": data.get("html_url"),
    }


def _gitlab(data: Any, _: str) -> Profile | None:
    if not isinstance(data, list) or not data:
        return None
    first = data[0]
    return {"Name shown": first.get("name"), "Profile": first.get("web_url"), "State": first.get("state")}


def _keybase(data: Any, _: str) -> Profile | None:
    them = (data.get("them") or [None])[0] if isinstance(data, dict) else None
    if not them:
        return None
    profile, basics = them.get("profile") or {}, them.get("basics") or {}
    proofs = [p for p in (them.get("proofs_summary") or {}).get("all") or [] if p.get("state") == 1]
    return {
        "Name shown": profile.get("full_name"),
        "About": profile.get("bio"),
        "Joined": _date(basics.get("ctime")),
        "Profile": f"https://keybase.io/{basics.get('username', '')}",
        "_proofs": [(str(p.get("proof_type")), str(p.get("nametag"))) for p in proofs],
    }


def _hacker_news(data: Any, user: str) -> Profile | None:
    if not data:
        return None
    return {
        "About": _strip(data.get("about") or "")[:300] or None,
        "Joined": _date(data.get("created")),
        "Karma": data.get("karma"),
        "Profile": f"https://news.ycombinator.com/user?id={user}",
    }


def _dev(data: Any, user: str) -> Profile | None:
    return {
        "Name shown": data.get("name"),
        "About": data.get("summary"),
        "Website": data.get("website_url"),
        "Profile": f"https://dev.to/{user}",
    }


def _docker(data: Any, user: str) -> Profile | None:
    return {
        "Name shown": data.get("full_name"),
        "Website": data.get("profile_url"),
        "Joined": _date(data.get("date_joined")),
        "Profile": f"https://hub.docker.com/u/{user}",
    }


def _lichess(data: Any, user: str) -> Profile | None:
    if data.get("disabled"):
        return {"State": "closed", "Profile": f"https://lichess.org/@/{user}"}
    profile = data.get("profile") or {}
    return {
        "About": profile.get("bio"),
        "Joined": _date(data.get("createdAt")),
        "Profile": f"https://lichess.org/@/{user}",
    }


def _chess(data: Any, _: str) -> Profile | None:
    return {"Name shown": data.get("name"), "Joined": _date(data.get("joined")), "Profile": data.get("url")}


PLATFORMS = [
    Platform("GitHub", "https://api.github.com/users/{}", _github),
    Platform("GitLab", "https://gitlab.com/api/v4/users?username={}", _gitlab),
    Platform(
        "Keybase",
        "https://keybase.io/_/api/1.0/user/lookup.json?usernames={}&fields=basics,profile,proofs_summary",
        _keybase,
    ),
    Platform("Hacker News", "https://hacker-news.firebaseio.com/v0/user/{}.json", _hacker_news),
    Platform("DEV", "https://dev.to/api/users/by_username?url={}", _dev),
    Platform("Docker Hub", "https://hub.docker.com/v2/users/{}/", _docker),
    Platform("Lichess", "https://lichess.org/api/user/{}", _lichess),
    Platform("Chess.com", "https://api.chess.com/pub/player/{}", _chess),
]
PROOF_NAMES = {
    "github": "GitHub",
    "hackernews": "Hacker News",
    "reddit": "Reddit",
    "twitter": "Twitter",
    "facebook": "Facebook",
    "mastodon": "Mastodon",
}


def account(platform: str, user: str) -> EntityRef:
    return EntityRef(type="account", value=f"{platform}: {user}"[:255])


async def accounts(ctx: Context, user: str) -> Result:
    findings, missing, unknown = [], [], []
    name = EntityRef(type="username", value=user)
    for platform in PLATFORMS:
        url = platform.api.format(quote(user, safe=""))
        try:
            profile = platform.read(await ctx.http.get_json(url), user)
        except NotFound:
            profile = None
        except SourceError:
            unknown.append(platform.name)
            continue
        if profile is None:
            missing.append(platform.name)
            continue
        proofs = profile.pop("_proofs", [])
        shown = {k: str(v)[:300] for k, v in profile.items() if v not in (None, "", [])}
        me = account(platform.name, user)
        entities, relations = [me, name], [RelationRef(source=me, type="uses_name", target=name)]
        website = shown.get("Website", "")
        try:
            site = parse(website if "://" in website else f"https://{website}") if website else None
        except NotUsable:
            site = None
        if site is not None:
            host = site.value if site.type == "domain" else (urlsplit(site.value).hostname or "")
            other = EntityRef(type="domain", value=host)
            entities.append(other)
            relations.append(RelationRef(source=me, type="links_to", target=other))
        for kind, tag in proofs:
            if kind in PROOF_NAMES:
                other = account(PROOF_NAMES[kind], tag)
            elif kind in {"generic_web_site", "dns"}:
                other = EntityRef(type="domain", value=(urlsplit(tag).hostname or tag).lower()[:255])
            else:
                continue
            entities.append(other)
            relations.append(RelationRef(source=me, type="proves", target=other))
        joined = shown.get("Joined")
        proven = [f"{k} {t}" for k, t in proofs]
        findings.append(
            Finding(
                topic="accounts",
                statement=f"An account named “{user}” exists on {platform.name}"
                + (f", created on {joined}." if joined else "."),
                meaning="The same name on different sites can belong to different people. A matching name alone "
                "proves nothing about who uses an account."
                + (
                    " Keybase confirms its links to other accounts cryptographically, which is much stronger."
                    if proven
                    else ""
                ),
                nature="reported",
                confidence="high",
                reliability="high",
                source_name=platform.name,
                source_url=shown.get("Profile") or url,
                method="Public profile lookup",
                excerpt=shorten(
                    "\n".join([*(f"{k}: {v}" for k, v in shown.items()), *(f"Proven: {p}" for p in proven)])
                ),
                entities=entities,
                relations=relations,
                events=[Event(date=joined, label=f"The {platform.name} account “{user}” was created")]
                if joined
                else [],
            )
        )
    checked = [p.name for p in PLATFORMS if p.name not in unknown]
    findings.append(
        Finding(
            topic="accounts",
            statement=f"“{user}” was looked up on {len(checked)} sites: found on "
            f"{len(checked) - len(missing)}, not found on {len(missing)}.",
            meaning="Not found means the site has no public account with exactly this name today. Sites not "
            "listed here were not checked.",
            nature="observed",
            confidence="medium",
            reliability="high",
            source_name="Public profile lookups",
            method="Public profile lookup",
            entities=[name],
            excerpt=f"Not found: {', '.join(missing) or 'none'}\nCould not be checked: {', '.join(unknown) or 'none'}",
        )
    )
    note = f"Could not check: {', '.join(unknown)}." if unknown else None
    return Result(findings=findings, note=note)


def variations(user: str) -> list[str]:
    parts = [p for p in re.split(r"[._-]+", user) if p]
    base = re.sub(r"\d+$", "", user)
    found = {user.lower(), "".join(parts).lower(), *(sep.join(parts).lower() for sep in "._-"), base.lower()}
    if len(parts) == 2:
        found |= {f"{parts[1]}{parts[0]}".lower(), f"{parts[0][0]}{parts[1]}".lower()}
    found.discard(user.lower())
    return sorted(v for v in found if 2 <= len(v) <= 40)[:6]


async def variants(ctx: Context, user: str) -> Result:
    found = variations(user)
    if not found:
        return Result(note="There are no common variations of this name.")
    me = EntityRef(type="username", value=user)
    others = [EntityRef(type="username", value=v) for v in found]
    return Result(
        findings=[
            Finding(
                topic="variants",
                statement=f"Common variations of “{user}”: {', '.join(found)}.",
                meaning="These were not looked up. A variation is even more likely than the name itself to belong to "
                "someone else. Your local AI may look up a few if they help.",
                nature="interpretation",
                confidence="low",
                reliability="medium",
                source_name="Katzenauge",
                method="Spelling rules",
                excerpt="\n".join(found),
                entities=[me, *others],
                relations=[RelationRef(source=o, type="variant_of", target=me) for o in others],
            )
        ]
    )


async def mentions(ctx: Context, user: str) -> Result:
    # Pages about a person are not opened automatically. The AI may choose a few if they help.
    return await _search_result(ctx, f'"{user}"', f"A search for “{user}”", 0)


STEPS = [
    Step(
        "username.accounts",
        "usernames",
        "username",
        "Look for public accounts with this name",
        "8 sites, such as GitHub and Keybase",
        accounts,
        quick=True,
        timeout_seconds=300,
    ),
    Step(
        "username.variants",
        "usernames",
        "username",
        "List common variations of the name",
        "no one, this happens here",
        variants,
    ),
    Step(
        "username.mentions",
        "usernames",
        "username",
        "Search for public mentions of the name",
        "your search service",
        mentions,
        needs_key="search",
    ),
]
