"""Registration data (RDAP, the successor of WHOIS), reduced to what is needed.

Registration records can name private people. Only organization names, dates and technical
details are read here, so personal contact data is never stored or shown.
"""

from datetime import datetime
from ipaddress import ip_address, ip_network
from typing import Any
from urllib.parse import quote

from ..net import GuardedClient, SourceError

BOOTSTRAP = "https://data.iana.org/rdap/{}.json"
# DENIC runs RDAP for .de but may be missing from IANA's list.
EXTRA_SERVERS = {"de": "https://rdap.denic.de/"}


async def domain_server(http: GuardedClient, domain: str) -> str | None:
    ending = domain.rpartition(".")[2]
    services = (await http.cached_json(BOOTSTRAP.format("dns")))["services"]
    for endings, urls in services:
        if ending in endings:
            return _https(urls)
    return EXTRA_SERVERS.get(ending)


async def ip_server(http: GuardedClient, address: str) -> str:
    ip = ip_address(address)
    services = (await http.cached_json(BOOTSTRAP.format(f"ipv{ip.version}")))["services"]
    matches = [
        (ip_network(block).prefixlen, urls)
        for blocks, urls in services
        for block in blocks
        if ip in ip_network(block)
    ]
    server = _https(max(matches)[1]) if matches else None
    if server is None:
        raise SourceError("No registry is responsible for this address.")
    return server


def _https(urls: list[str]) -> str | None:
    url = next((u for u in urls if u.startswith("https://")), None)
    return url if url is None or url.endswith("/") else f"{url}/"


def record_url(server: str, kind: str, value: str) -> str:
    return f"{server}{kind}/{quote(value, safe=':')}"


def _card(entity: dict[str, Any]) -> dict[str, str]:
    """The text fields of a jCard, by name."""
    card = entity.get("vcardArray")
    fields: dict[str, str] = {}
    if isinstance(card, list) and len(card) == 2 and isinstance(card[1], list):
        for item in card[1]:
            if isinstance(item, list) and len(item) >= 4:
                value = item[3][0] if isinstance(item[3], list) and item[3] else item[3]
                if isinstance(value, str):
                    fields.setdefault(str(item[0]), value.strip())
    return fields


def organization(record: dict[str, Any], role: str) -> str | None:
    """The organization with this role. Returns None for private people."""
    for entity in record.get("entities") or []:
        if role in (entity.get("roles") or []):
            card = _card(entity)
            # Registrars are always companies. Others must say that they are one.
            is_company = role == "registrar" or card.get("kind", "").lower() == "org"
            name = card.get("org") or (card.get("fn") if is_company else None)
            if name and "redacted" not in name.lower() and "privacy" not in name.lower():
                return name[:200]
    return None


def abuse_mailbox(record: dict[str, Any]) -> str | None:
    """The address for reporting misuse, if it is a shared mailbox."""
    pending = list(record.get("entities") or [])
    while pending:
        entity = pending.pop(0)
        pending += entity.get("entities") or []
        if "abuse" in (entity.get("roles") or []):
            mail = _card(entity).get("email", "")
            if mail.lower().startswith(("abuse", "noc", "security", "cert", "soc", "report")):
                return mail[:200]
    return None


def dates(record: dict[str, Any]) -> dict[str, str]:
    """Event dates as YYYY-MM-DD."""
    result = {}
    for event in record.get("events") or []:
        try:
            when = datetime.fromisoformat(str(event.get("eventDate")).replace("Z", "+00:00"))
        except ValueError:
            continue
        result[str(event.get("eventAction"))] = when.date().isoformat()
    return result
