"""Finds agreement and contradiction between sources. Fixed rules only, no AI."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import Literal

from ..identifiers import registered_domain

Triple = tuple[str, str, str]


@dataclass(frozen=True)
class Item:
    """One piece of evidence, reduced to what the rules need."""

    id: int
    number: int
    source: str
    target: str
    relations: frozenset[Triple]
    #: How the target is shown, such as a file name.
    label: str = ""


@dataclass(frozen=True)
class FoundLink:
    kind: Literal["supports", "contradicts", "connects"]
    title: str
    explanation: str
    first: Item
    second: Item


@dataclass(frozen=True)
class Shared:
    """Two investigated domains use the same thing."""

    statement: str
    detail: str
    evidence: tuple[int, ...]
    kind: Literal["hypothesis", "interpretation"] = "hypothesis"
    confidence: Literal["low", "medium"] = "low"


def _objects(item: Item, relation: str) -> dict[str, frozenset[str]]:
    """What the evidence says about ``relation``: {subject: {objects}}"""
    found: dict[str, set[str]] = defaultdict(set)
    for subject, kind, value in item.relations:
        if kind == relation:
            found[subject].add(value)
    return {k: frozenset(v) for k, v in found.items()}


def compare(items: list[Item]) -> list[FoundLink]:
    links = []
    for a, b in combinations(items, 2):
        links += _name_servers(a, b) + _countries(a, b) + _names(a, b) + _names(b, a)
    return links


def _name_servers(a: Item, b: Item) -> list[FoundLink]:
    if a.source == b.source:
        return []
    left, right = _objects(a, "name_server"), _objects(b, "name_server")
    result = []
    for domain in left.keys() & right.keys():
        if left[domain] == right[domain]:
            result.append(
                FoundLink(
                    "supports",
                    f"Two sources name the same name servers for {domain}",
                    "The registry and DNS agree, so this information is current.",
                    a,
                    b,
                )
            )
        else:
            result.append(
                FoundLink(
                    "contradicts",
                    f"Sources name different name servers for {domain}",
                    "The registry and DNS do not agree. This happens while a domain moves to another "
                    "provider, or when an entry is out of date.",
                    a,
                    b,
                )
            )
    return result


def _countries(a: Item, b: Item) -> list[FoundLink]:
    result = []
    for one, two in ((a, b), (b, a)):
        registered, estimated = _objects(one, "registered_in"), _objects(two, "estimated_in")
        for address in registered.keys() & estimated.keys():
            here, there = min(registered[address]), min(estimated[address])
            if here == there:
                result.append(
                    FoundLink(
                        "supports",
                        f"Two sources place {address} in {here}",
                        "The registry and the region estimate name the same country.",
                        one,
                        two,
                    )
                )
            else:
                result.append(
                    FoundLink(
                        "contradicts",
                        f"Sources place {address} in different countries",
                        f"The registry says {here}, the region estimate says {there}. Large providers "
                        "register addresses in one country and use them in another, so neither has to "
                        "be wrong.",
                        one,
                        two,
                    )
                )
    return result


def _names(forward: Item, backward: Item) -> list[FoundLink]:
    """A domain leads to an address, and the address carries a name of the same domain."""
    result = []
    for address, names in _objects(backward, "reverse_name").items():
        for domain, addresses in _objects(forward, "resolves_to").items():
            own = {n for n in names if registered_domain(n) == registered_domain(domain)}
            if address in addresses and own:
                result.append(
                    FoundLink(
                        "supports",
                        f"{domain} and {address} point to each other",
                        f"The domain leads to the address, and the address is named {min(own)}. The "
                        "address is probably used mainly for this domain.",
                        forward,
                        backward,
                    )
                )
    return result


def shared_infrastructure(items: list[Item]) -> list[Shared]:
    result = []
    for a, b in combinations(items, 2):
        if a.target == b.target:
            continue
        for relation, what, caution in (
            (
                "resolves_to",
                "the same internet address",
                "Hosting companies put many unrelated websites on one address.",
            ),
            (
                "name_server",
                "the same name servers",
                "Large DNS providers give the same servers to many unrelated customers.",
            ),
        ):
            left = _objects(a, relation).get(a.target, frozenset())
            right = _objects(b, relation).get(b.target, frozenset())
            # Address sets may overlap in part. Name servers must match completely to mean much.
            if relation == "resolves_to":
                common = left & right
            else:
                common = left if left == right else frozenset()
            if common:
                result.append(
                    Shared(
                        f"{a.target} and {b.target} use {what} and may be run by the same operator.",
                        f"Shared: {', '.join(sorted(common)[:4])}. {caution} Look for further shared "
                        "details before relying on this.",
                        tuple(sorted({a.number, b.number})),
                    )
                )
    unique = {s.statement: s for s in reversed(result)}
    return list(reversed(unique.values()))


def shared_mentions(items: list[Item]) -> list[FoundLink]:
    """Two files mention the same thing, or a file mentions something that was investigated."""
    found: dict[str, FoundLink] = {}
    targets = {i.target for i in items}
    for a, b in combinations(items, 2):
        if a.target == b.target:
            continue
        left = {v for _, kind, v in a.relations if kind == "mentions"}
        right = {v for _, kind, v in b.relations if kind == "mentions"}
        for value in sorted(left & right)[:5]:
            title = f"{a.label or a.target} and {b.label or b.target} both mention {value}"
            found.setdefault(
                title,
                FoundLink(
                    "connects", title, "A shared mention can connect two files, or be a coincidence.", a, b
                ),
            )
        for one, other, mentioned in ((a, b, left), (b, a, right)):
            if other.target in mentioned and other.target in targets:
                title = f"{one.label or one.target} mentions {other.target}, which was investigated"
                found.setdefault(
                    title,
                    FoundLink("connects", title, "The findings about it may explain the file.", one, other),
                )
    return list(found.values())


def shared_accounts(items: list[Item]) -> list[Shared]:
    """Accounts that point to the same website, or that Keybase links by proof."""
    links: dict[str, dict[str, int]] = defaultdict(dict)
    found: dict[str, int] = {}
    proofs: list[tuple[str, str, int]] = []
    for item in items:
        for subject, kind, value in item.relations:
            if kind == "links_to" and subject.count(": ") == 1 and "://" not in subject:
                links[value].setdefault(subject, item.number)
            elif kind == "uses_name":
                found[subject] = item.number
            elif kind == "proves":
                proofs.append((subject, value, item.number))
    result = []
    for site, accounts in links.items():
        if len(accounts) >= 2:
            names = sorted(accounts)
            result.append(
                Shared(
                    f"The accounts {', '.join(names)} all link to {site} and may have the same owner.",
                    "Linking to the same website is a hint, not proof. Popular sites are linked by many unrelated people.",
                    tuple(sorted(set(accounts.values()))),
                )
            )
    for subject, other, number in proofs:
        if other in found and other != subject:
            result.append(
                Shared(
                    f"{subject} and {other} are probably run by the same person or group.",
                    "Keybase confirmed with a cryptographic proof that the owner of one account controls the other. "
                    "It does not show who that owner is.",
                    tuple(sorted({number, found[other]})),
                    "interpretation",
                    "medium",
                )
            )
    return result
