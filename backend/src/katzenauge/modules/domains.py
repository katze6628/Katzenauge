"""Domain steps: registration, DNS and certificates."""

import asyncio
import re
from collections.abc import Iterable
from ipaddress import ip_address

from ..identifiers import Identifier, is_public, registered_domain
from ..net import NotFound
from . import rdap
from .base import Context, EntityRef, Event, Finding, RelationRef, Result, Step, shorten

MAX_NAMES = 200
MAX_ADDRESSES = 4
EVENTS = {
    "Registered": "was registered",
    "Last changed": "had its registration changed",
    "Expires": "registration runs out unless it is renewed",
}
CERTSPOTTER = "https://api.certspotter.com/v1/issuances"


def _registration(domain: str, source: str, url: str | None, method: str, excerpt: dict[str, str]) -> Finding:
    own = EntityRef(type="domain", value=domain)
    parts = [f"{domain} is registered"]
    if registrar := excerpt.get("Registrar"):
        parts.append(f"through {registrar}")
    if created := excerpt.get("Registered"):
        parts.append(f"since {created}")
    entities, relations = [own], []
    for label, kind in (("Registrar", "registered_through"), ("Holder", "held_by")):
        if name := excerpt.get(label):
            other = EntityRef(type="organization", value=name)
            entities.append(other)
            relations.append(RelationRef(source=own, type=kind, target=other))
    for name in _hosts(n.split()[0] for n in excerpt.get("Name servers", "").split(",") if n.strip()):
        other = EntityRef(type="domain", value=name)
        entities.append(other)
        relations.append(RelationRef(source=own, type="name_server", target=other))
    events = [
        Event(date=excerpt[key], label=f"{domain} {what}")
        for key, what in EVENTS.items()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", excerpt.get(key, ""))
    ]
    holder = (
        f"The registry names {excerpt['Holder']} as the holder. "
        if "Holder" in excerpt
        else "The holder is not shown here, which is normal: many registries keep it private, and "
        "Katzenauge does not collect names of private people. "
    )
    return Finding(
        topic="registration",
        statement=" ".join(parts) + ".",
        meaning=f"{holder}A registrar is the shop that sells domain names, not the owner.",
        nature="reported",
        confidence="high",
        reliability="high",
        source_name=source,
        source_url=url,
        method=method,
        entities=entities,
        relations=relations,
        events=events,
        excerpt=shorten("\n".join(f"{k}: {v}" for k, v in excerpt.items())),
    )


async def registration(ctx: Context, target: str) -> Result:
    domain = registered_domain(target)
    server = await rdap.domain_server(ctx.http, domain)
    if server is None:
        return await _whois(ctx, domain)
    url = rdap.record_url(server, "domain", domain)
    try:
        record = await ctx.http.get_json(url)
    except NotFound:
        return Result(note=f"The registry has no entry for {domain}. It may not be registered.")
    events = rdap.dates(record)
    servers = sorted(str(n.get("ldhName", "")).lower().rstrip(".") for n in record.get("nameservers") or [])
    fields = {
        "Domain": domain,
        "Registrar": rdap.organization(record, "registrar"),
        "Holder": rdap.organization(record, "registrant"),
        "Registered": events.get("registration"),
        "Last changed": events.get("last changed"),
        "Expires": events.get("expiration"),
        "Status": ", ".join(map(str, record.get("status") or [])),
        "Name servers": ", ".join(filter(None, servers)),
        "Abuse contact": rdap.abuse_mailbox(record),
    }
    kept = {k: v for k, v in fields.items() if v}
    return Result(findings=[_registration(domain, "Domain registry", url, "RDAP lookup", kept)])


#: The only WHOIS lines that are read. Contact lines are left out on purpose.
WHOIS_FIELDS = {
    "registrar": "Registrar",
    "creation date": "Registered",
    "created": "Registered",
    "registry expiry date": "Expires",
    "expiry date": "Expires",
    "updated date": "Last changed",
    "changed": "Last changed",
    "last-update": "Last changed",
    "status": "Status",
    "domain status": "Status",
    "nserver": "Name servers",
    "name server": "Name servers",
}


def parse_whois(text: str) -> dict[str, str]:
    found: dict[str, list[str]] = {}
    for line in text.splitlines():
        key, separator, value = line.partition(":")
        label = WHOIS_FIELDS.get(key.strip().lower())
        if separator and label and value.strip():
            found.setdefault(label, []).append(value.strip()[:200])
    result = {}
    for label, values in found.items():
        joined = label in {"Status", "Name servers"}
        value = ", ".join(dict.fromkeys(values)) if joined else values[0]
        if label in {"Registered", "Expires", "Last changed"}:
            value = match[0] if (match := re.match(r"\d{4}-\d{2}-\d{2}", value)) else value
        result[label] = value
    return result


async def _whois(ctx: Context, domain: str) -> Result:
    ending = domain.rpartition(".")[2]
    referral = await ctx.http.whois("whois.iana.org", ending)
    match = re.search(r"^whois:\s*([a-z0-9.-]+)\s*$", referral, re.MULTILINE | re.IGNORECASE)
    if match is None:
        return Result(note=f"The registry for .{ending} offers no public lookup.")
    server = match[1].lower()
    fields = parse_whois(await ctx.http.whois(server, domain))
    if not fields:
        return Result(note=f"{server} gave no usable details. The domain may not be registered.")
    finding = _registration(
        domain, f"WHOIS server {server}", None, "WHOIS lookup", {"Domain": domain, **fields}
    )
    return Result(findings=[finding.model_copy(update={"confidence": "medium"})])


async def dns_records(ctx: Context, domain: str) -> Result:
    names = ("A", "AAAA", "MX", "NS", "TXT")
    answers = dict(
        zip(
            [*names, "DMARC"],
            await asyncio.gather(
                *(ctx.dns.query(domain, n) for n in names), ctx.dns.query(f"_dmarc.{domain}", "TXT")
            ),
            strict=True,
        )
    )
    own = EntityRef(type="domain", value=domain)
    findings = []

    def add(statement: str, meaning: str, records: list[str], others: list[EntityRef], relation: str) -> None:
        findings.append(
            Finding(
                topic="dns",
                statement=statement,
                meaning=meaning,
                nature="observed",
                confidence="high",
                reliability="high",
                source_name="DNS",
                method="DNS query",
                excerpt=shorten("\n".join(records)),
                entities=[own, *others],
                relations=[RelationRef(source=own, type=relation, target=o) for o in others],
            )
        )

    addresses = answers["A"] + answers["AAAA"]
    if addresses:
        add(
            f"{domain} leads to {_count(addresses, 'internet address', 'internet addresses')}: "
            f"{_listing(addresses)}.",
            "These are the computers that answer when someone opens the domain. They often belong "
            "to a hosting company and can serve many unrelated websites.",
            addresses,
            [EntityRef(type="ip", value=a) for a in addresses],
            "resolves_to",
        )
    if hosts := _hosts(r.split(" ", 1)[1] for r in answers["MX"]):
        add(
            f"Email for {domain} is handled by {_listing(hosts)}.",
            "The names often show which email provider is used.",
            answers["MX"],
            hosts_as_entities(hosts),
            "mail_handled_by",
        )
    if hosts := _hosts(answers["NS"]):
        add(
            f"The address book entries (DNS) of {domain} are kept by {_listing(hosts)}.",
            "Name servers tell the internet where the domain leads. They often reveal the "
            "hosting or DNS provider.",
            answers["NS"],
            hosts_as_entities(hosts),
            "name_server",
        )
    if answers["TXT"] or answers["DMARC"]:
        spf = any(t.lower().startswith("v=spf1") for t in answers["TXT"])
        dmarc = any(t.lower().startswith("v=dmarc1") for t in answers["DMARC"])
        protection = {
            (True, True): "publishes both common protections against forged email (SPF and DMARC)",
            (True, False): "publishes SPF against forged email, but no DMARC policy",
            (False, True): "publishes a DMARC policy against forged email, but no SPF",
            (False, False): "publishes no protection against forged email (SPF or DMARC)",
        }[spf, dmarc]
        add(
            f"{domain} {protection}.",
            "These notes can be read by anyone. Besides email rules, they often contain "
            "confirmation codes that show which online services are used.",
            answers["TXT"] + answers["DMARC"],
            [],
            "",
        )
    if not findings:
        return Result(note=f"DNS has no entries for {domain}. It may not be in use.")
    public = [a for a in addresses if is_public(ip_address(a))]
    return Result(
        findings=findings,
        follow_ups=[Identifier(type="ip", value=str(ip_address(a))) for a in public[:MAX_ADDRESSES]],
        note=f"Only the first {MAX_ADDRESSES} addresses are examined further."
        if len(public) > MAX_ADDRESSES
        else None,
    )


async def certificates(ctx: Context, domain: str) -> Result:
    params = [("domain", domain), ("include_subdomains", "true"), ("expand", "dns_names")]
    key = ctx.keys.certspotter_key
    issued = await ctx.http.get_json(CERTSPOTTER, params, {"Authorization": f"Bearer {key}"} if key else None)
    names = {
        n.lower()
        for entry in issued
        for n in entry.get("dns_names") or []
        if n.lower() == domain or n.lower().endswith(f".{domain}")
    }
    found = sorted(n for n in names if not n.startswith("*.") and n != domain)
    if not issued:
        return Result(note="No valid certificates were found in the public logs.")
    newest = max((str(entry.get("not_before", ""))[:10] for entry in issued), default="")
    events = (
        [Event(date=newest, label=f"Newest valid certificate for {domain} was issued")]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", newest)
        else []
    )
    url = f"{CERTSPOTTER}?domain={domain}&include_subdomains=true&expand=dns_names"
    own = EntityRef(type="domain", value=domain)
    shown = found[:MAX_NAMES]
    others = [EntityRef(type="domain", value=n) for n in shown if len(n) <= 255]
    statement = (
        f"Public certificates mention {_count(found, 'further name', 'further names')} under "
        f"{domain}: {_listing(found)}."
        if found
        else f"Public certificates exist for {domain}, but name no specific subdomains."
    )
    return Result(
        findings=[
            Finding(
                topic="certificates",
                statement=statement,
                meaning="Websites need certificates for secure connections, and every one is listed "
                "publicly. A name in the list was planned or used at some point. It may not be online.",
                nature="reported",
                confidence="high",
                reliability="high",
                source_name="Cert Spotter (certificate logs)",
                source_url=url,
                method="Certificate transparency search",
                excerpt=shorten("\n".join(sorted(names))),
                entities=[own, *others],
                relations=[RelationRef(source=o, type="subdomain_of", target=own) for o in others],
                events=events,
            )
        ],
        note="Only the first page of certificates was read, so more names may exist."
        if len(issued) >= 100 or len(found) > MAX_NAMES
        else None,
    )


def _hosts(records: Iterable[str]) -> list[str]:
    names = {str(r).strip().lower().rstrip(".") for r in records}
    return sorted(n for n in names if n)


def hosts_as_entities(hosts: list[str]) -> list[EntityRef]:
    return [EntityRef(type="domain", value=h) for h in hosts]


def _count(items: list[str], one: str, many: str) -> str:
    return f"{len(items)} {one if len(items) == 1 else many}"


def _listing(items: list[str], limit: int = 4) -> str:
    rest = len(items) - limit
    text = ", ".join(items[:limit])
    return f"{text} and {rest} more" if rest > 0 else text


STEPS = [
    Step(
        "domain.registration",
        "domains",
        "domain",
        "Look up the registration",
        "the responsible registry",
        registration,
        quick=True,
        aim=registered_domain,
    ),
    Step(
        "domain.dns",
        "domains",
        "domain",
        "Read the DNS entries",
        "your DNS server",
        dns_records,
        quick=True,
    ),
    Step(
        "domain.certificates",
        "domains",
        "domain",
        "Search public certificates for subdomains",
        "Cert Spotter",
        certificates,
    ),
]
