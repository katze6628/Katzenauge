"""Rule-based reading of text: language, frequent words, dates, addresses and writing style."""

import re
from collections import Counter
from datetime import date
from ipaddress import ip_address

from ..identifiers import NotUsable, is_public, parse

STOPWORDS = {
    "en": "the and to of a in is that for it on with as was be this are by at or from have not an you but they his her which we will has can all their been were one more there if so also its about would into than other",
    "de": "der die und in den von zu das mit sich des auf für ist im dem nicht ein eine als auch es an werden aus er hat dass sie nach wird bei einer um am sind noch wie einem über einen so zum war haben nur oder aber vor zur bis mehr durch man sein wurde",
    "fr": "le la les de des et un une du est en que qui dans pour pas sur au avec ce il elle par plus sont ou se ne aux son sa ses",
    "es": "el la los las de del y que en un una por con para es se no al lo como más su sus pero o este esta",
    "it": "il la le di e che un una per con non è sono del della dei delle si da nel nella come più ma",
    "nl": "de het een en van in is dat op te zijn met voor niet aan er ook als bij door maar om uit dan",
    "pt": "o a os as de do da dos das e que um uma em para com não por se na no mais como mas ao",
}
STOP = {code: set(words.split()) for code, words in STOPWORDS.items()}
LANGUAGES = {
    "en": "English",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "nl": "Dutch",
    "pt": "Portuguese",
}
WORD = re.compile(r"[^\W\d_][\w'’-]*[^\W_]|[^\W\d_]", re.UNICODE)
MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "january jan januar jänner",
            "february feb februar",
            "march mar märz maerz",
            "april apr",
            "may mai",
            "june jun juni",
            "july jul juli",
            "august aug",
            "september sep sept",
            "october oct oktober okt",
            "november nov",
            "december dec dezember dez",
        ),
        1,
    )
    for name in names.split()
}
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), (1, 2, 3)),
    (re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b"), (3, 2, 1)),
    (re.compile(rf"\b(\d{{1,2}})\.?\s+({_MONTH})\.?\s+(\d{{4}})\b", re.IGNORECASE), (3, 2, 1)),
    (re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.IGNORECASE), (3, 1, 2)),
]
EMAIL = re.compile(r"\b[\w.+-]{1,64}@([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b", re.IGNORECASE)
URL = re.compile(r"\bhttps?://[^\s<>\"')\]]{3,300}", re.IGNORECASE)
DOMAIN = re.compile(
    r"(?<![@\w.-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}(?![\w-])", re.IGNORECASE
)
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\.?\d)")
LIMIT = 40


def words(text: str) -> list[str]:
    return WORD.findall(text)


def language(text: str) -> str | None:
    counts = Counter(w.lower() for w in words(text[:200_000]))
    scores = {code: sum(counts[w] for w in stop) for code, stop in STOP.items()}
    best = max(scores, key=lambda code: scores[code])
    total = sum(counts.values())
    return best if total >= 20 and scores[best] >= total * 0.08 else None


def keywords(text: str, code: str | None, count: int = 10) -> list[str]:
    stop = set().union(*STOP.values()) if code is None else STOP[code] | STOP["en"]
    found = Counter(w.lower() for w in words(text) if len(w) >= 4 and w.lower() not in stop)
    return [word for word, times in found.most_common(count) if times >= 2]


def dates(text: str) -> list[tuple[str, str]]:
    """Dates with the sentence part they appear in, oldest first."""
    found: dict[str, str] = {}
    for pattern, (y, m, d) in DATE_PATTERNS:
        for match in pattern.finditer(text):
            month = match[m]
            number = int(month) if month.isdigit() else MONTHS.get(month.lower().rstrip("."), 0)
            try:
                when = date(int(match[y]), number, int(match[d]))
            except ValueError:
                continue
            if 1900 <= when.year <= 2100 and when.isoformat() not in found:
                start, end = max(0, match.start() - 70), min(len(text), match.end() + 70)
                found[when.isoformat()] = re.sub(r"\s+", " ", text[start:end]).strip()
    return sorted(found.items())[:LIMIT]


def mentions(text: str) -> dict[str, list[str]]:
    """Email addresses, web addresses, domains and public IP addresses in the text."""
    emails = list(dict.fromkeys(m[0].lower() for m in EMAIL.finditer(text)))[:LIMIT]
    urls = list(dict.fromkeys(m[0].rstrip(".,;:") for m in URL.finditer(text)))[:LIMIT]
    domains: dict[str, None] = {}
    for candidate in [m[0] for m in DOMAIN.finditer(text)] + [m[1] for m in EMAIL.finditer(text)]:
        try:
            target = parse(candidate)
        except NotUsable:
            continue
        if target.type == "domain":
            domains[target.value] = None
    addresses = []
    for candidate in IPV4.findall(text):
        try:
            if is_public(ip_address(candidate)) and candidate not in addresses:
                addresses.append(candidate)
        except ValueError:
            continue
    return {"domain": list(domains)[:LIMIT], "ip": addresses[:LIMIT], "email": emails, "url": urls}


def style(text: str) -> dict[str, float] | None:
    """How the text is written. Describes the text only, never its author."""
    all_words = words(text)
    if len(all_words) < 300:
        return None
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if words(s)]
    return {
        "words": len(all_words),
        "sentence_length": round(len(all_words) / max(1, len(sentences)), 1),
        "word_length": round(sum(map(len, all_words)) / len(all_words), 1),
        "vocabulary": round(len({w.lower() for w in all_words[:5000]}) / min(5000, len(all_words)), 2),
        "questions": round(sum(s.rstrip().endswith("?") for s in sentences) / max(1, len(sentences)), 2),
    }


def shingles(text: str, size: int = 5) -> set[int]:
    tokens = [w.lower() for w in words(text[:300_000])]
    return {hash(tuple(tokens[i : i + size])) for i in range(max(0, len(tokens) - size + 1))}


def overlap(a: set[int], b: set[int]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0
