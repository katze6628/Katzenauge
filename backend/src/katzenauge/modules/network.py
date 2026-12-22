"""IP address steps: network, registration, reverse name, region and reputation."""

import json
from pathlib import Path

from . import rdap
from .base import Context, EntityRef, Finding, RelationRef, Result, Step, shorten

RIPESTAT = "https://stat.ripe.net/data/{}/data.json"
ABUSEIPDB = "https://api.abuseipdb.com/api/v2/check"
COUNTRIES: dict[str, str] = json.loads((Path(__file__).parent / "countries.json").read_text(encoding="utf-8"))
NOT_A_PERSON = "This describes the network, not the person using the address."


async def _ripestat(ctx: Context, call: str, address: str) -> tuple[dict[str, object], str]:
    params = [("resource", address), ("sourceapp", "katzenauge")]
    reply = await ctx.http.get_json(RIPESTAT.format(call), params)
    return reply["data"], f"{RIPESTAT.format(call)}?resource={address}"


async def routing(ctx: Context, address: str) -> Result:
    data, url = await _ripestat(ctx, "prefix-overview", address)
    asns = data.get("asns")
    if not data.get("announced") or not isinstance(asns, list) or not asns:
        return Result(note=f"{address} is not reachable on the public internet at the moment.")
    own = EntityRef(type="ip", value=address)
    findings = []
    for entry in asns[:3]:
        number, holder = f"AS{entry['asn']}", str(entry.get("holder") or "unknown operator")
        network = EntityRef(type="network", value=f"{number} {holder}"[:255])
        findings.append(
            Finding(
                topic="network",
                statement=f"{address} belongs to the network of {holder} ({number}).",
                meaning=f"This is usually the internet or hosting provider. {NOT_A_PERSON}",
                nature="reported",
                confidence="high",
                reliability="high",
                source_name="RIPEstat",
                source_url=url,
                method="Routing lookup",
                excerpt=f"Network: {number}\nOperator: {holder}\nRange: {data.get('resource')}",
                entities=[own, network],
                relations=[RelationRef(source=own, type="part_of", target=network)],
            )
        )
    return Result(findings=findings)


async def registration(ctx: Context, address: str) -> Result:
    url = rdap.record_url(await rdap.ip_server(ctx.http, address), "ip", address)
    record = await ctx.http.get_json(url)
    owner = rdap.organization(record, "registrant")
    fields = {
        "Range": f"{record.get('startAddress')} to {record.get('endAddress')}",
        "Name": record.get("name"),
        "Organization": owner,
        "Country": record.get("country"),
        "Last changed": rdap.dates(record).get("last changed"),
        "Abuse contact": rdap.abuse_mailbox(record),
    }
    own = EntityRef(type="ip", value=address)
    entities, relations = [own], []
    if owner:
        other = EntityRef(type="organization", value=owner)
        entities.append(other)
        relations.append(RelationRef(source=own, type="assigned_to", target=other))
    if code := str(record.get("country") or ""):
        land = EntityRef(type="country", value=COUNTRIES.get(code.upper(), code))
        entities.append(land)
        relations.append(RelationRef(source=own, type="registered_in", target=land))
    name = owner or record.get("name") or "an operator that is not named"
    contact = " Misuse can be reported to the abuse contact." if fields["Abuse contact"] else ""
    return Result(
        findings=[
            Finding(
                topic="registration",
                statement=f"The address range of {address} is assigned to {name}.",
                meaning=f"Ranges are assigned to providers and companies. {NOT_A_PERSON}{contact}",
                nature="reported",
                confidence="high",
                reliability="high",
                source_name="IP registry",
                source_url=url,
                method="RDAP lookup",
                entities=entities,
                relations=relations,
                excerpt=shorten("\n".join(f"{k}: {v}" for k, v in fields.items() if v)),
            )
        ]
    )


async def reverse_name(ctx: Context, address: str) -> Result:
    names = await ctx.dns.reverse(address)
    if not names:
        return Result(note=f"No name is set for {address}, which is common.")
    own = EntityRef(type="ip", value=address)
    others = [EntityRef(type="domain", value=n.lower()) for n in names[:10] if len(n) <= 255]
    return Result(
        findings=[
            Finding(
                topic="dns",
                statement=f"The operator calls {address} {', '.join(names[:3])}.",
                meaning="Operators choose this name freely, so it is a hint about its use, not proof.",
                nature="observed",
                confidence="medium",
                reliability="medium",
                source_name="DNS",
                method="Reverse DNS query",
                excerpt=shorten("\n".join(names)),
                entities=[own, *others],
                relations=[RelationRef(source=own, type="reverse_name", target=o) for o in others],
            )
        ]
    )


async def location(ctx: Context, address: str) -> Result:
    data, url = await _ripestat(ctx, "maxmind-geo-lite", address)
    resources = data.get("located_resources")
    places = [
        place
        for resource in (resources if isinstance(resources, list) else [])
        for place in resource.get("locations") or []
        if place.get("country") not in {None, "", "?"}
    ]
    if not places:
        return Result(note="No approximate region is known for this address.")
    place = max(places, key=lambda p: p.get("covered_percentage") or 0)
    code = str(place["country"])
    country, city = COUNTRIES.get(code, code), str(place.get("city") or "")
    own, land = EntityRef(type="ip", value=address), EntityRef(type="country", value=country)
    where = f"{country}, possibly near {city}" if city else country
    # Coordinates are left out: they look exact but only mark the middle of a large area.
    return Result(
        findings=[
            Finding(
                topic="location",
                statement=f"{address} is estimated to be in {where}.",
                meaning="This is a rough estimate and often wrong for the city. It shows where the "
                "provider's equipment may be, never a home address or a person.",
                nature="reported",
                confidence="low",
                reliability="medium",
                source_name="MaxMind GeoLite2 via RIPEstat",
                source_url=url,
                method="Region estimate",
                excerpt=f"Country: {country} ({code})\nCity: {city or 'not known'}",
                entities=[own, land],
                relations=[RelationRef(source=own, type="estimated_in", target=land)],
            )
        ]
    )


async def reputation(ctx: Context, address: str) -> Result:
    data = (
        await ctx.http.get_json(
            ABUSEIPDB,
            [("ipAddress", address), ("maxAgeInDays", "90")],
            {"Key": ctx.keys.abuseipdb_key or ""},
        )
    )["data"]
    score, reports = int(data["abuseConfidenceScore"]), int(data["totalReports"])
    statement = (
        f"{address} was reported {reports} {'time' if reports == 1 else 'times'} for misuse in the "
        f"last 90 days. The abuse score is {score} out of 100."
        if reports
        else f"No misuse of {address} was reported in the last 90 days."
    )
    kept = {
        k: data.get(k)
        for k in (
            "abuseConfidenceScore",
            "totalReports",
            "numDistinctUsers",
            "lastReportedAt",
            "usageType",
            "isp",
            "domain",
        )
    }
    return Result(
        findings=[
            Finding(
                topic="reputation",
                statement=statement,
                meaning="Reports come from volunteers and can be mistaken. Addresses are also reused, so "
                "a report may concern an earlier user.",
                nature="reported",
                confidence="medium",
                reliability="medium",
                source_name="AbuseIPDB",
                source_url=f"https://www.abuseipdb.com/check/{address}",
                method="Reputation lookup",
                excerpt=json.dumps(kept, indent=1, ensure_ascii=False),
                entities=[EntityRef(type="ip", value=address)],
            )
        ]
    )


STEPS = [
    Step("ip.routing", "network", "ip", "Find the provider", "RIPEstat", routing, quick=True),
    Step(
        "ip.registration",
        "network",
        "ip",
        "Look up who the address range is assigned to",
        "the responsible IP registry",
        registration,
        quick=True,
    ),
    Step(
        "ip.reverse",
        "network",
        "ip",
        "Read the name set by the operator",
        "your DNS server",
        reverse_name,
    ),
    Step("ip.location", "network", "ip", "Estimate the region", "RIPEstat", location),
    Step(
        "ip.reputation",
        "network",
        "ip",
        "Check reports of misuse",
        "AbuseIPDB",
        reputation,
        needs_key="abuseipdb_key",
    ),
]
