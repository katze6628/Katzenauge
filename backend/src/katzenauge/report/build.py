"""Collects what the report says. Everything here comes from saved results."""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime

from .. import __version__
from ..research.schemas import ConclusionOut, Detail, EvidenceOut, LinkOut

NATURE = {
    "observed": "Observed directly",
    "reported": "Reported by a source",
    "interpretation": "Interpretation",
    "hypothesis": "Unverified idea",
}
VERIFICATION = {
    "single_source": "One source",
    "corroborated": "A second source confirms a detail",
    "disputed": "Another source disagrees on a detail",
}
RELATIONS = {
    "resolves_to": "leads to",
    "mail_handled_by": "has its email handled by",
    "name_server": "uses the name server",
    "registered_through": "is registered through",
    "held_by": "is held by",
    "subdomain_of": "is a subdomain of",
    "part_of": "belongs to the network",
    "assigned_to": "is assigned to",
    "reverse_name": "is named",
    "estimated_in": "is estimated to be in",
    "registered_in": "is registered in",
    "mentions": "mentions",
    "recorded_at": "has location data for",
    "hosted_on": "is on",
    "links_to": "links to",
    "uses_name": "uses the name",
    "proves": "proves control of",
    "variant_of": "is a variation of",
}


@dataclass(frozen=True)
class RelationRow:
    source: str
    text: str
    targets: list[str]
    evidence: list[str]


@dataclass(frozen=True)
class TimelineRow:
    date: str
    label: str
    evidence: str
    future: bool


@dataclass(frozen=True)
class Report:
    item: Detail
    created: str
    version: str
    summary: list[ConclusionOut]
    summary_by_ai: bool
    facts: list[str]
    findings: list[tuple[str, list[EvidenceOut]]]
    methods: list[tuple[str, str, int]]
    relations: list[RelationRow]
    timeline: list[TimelineRow]
    contradictions: list[LinkOut]
    agreements: list[LinkOut]
    conclusions: list[ConclusionOut]
    limitations: list[str]
    assessment: list[str]
    nature: dict[str, str]
    starting: list[str]
    connections: list[LinkOut]
    verification: dict[str, str]


def timeline(evidence: list[EvidenceOut], today: date) -> list[TimelineRow]:
    rows = {
        (event.date, event.label): TimelineRow(event.date, event.label, e.id, event.date > today.isoformat())
        for e in reversed(evidence)
        for event in e.events
    }
    return [rows[key] for key in sorted(rows)]


def _relations(item: Detail) -> list[RelationRow]:
    grouped: dict[tuple[str, str], tuple[list[str], list[str]]] = {}
    for r in item.relations:
        # "is a subdomain of" reads better the other way round, as one row instead of hundreds.
        subject, text, other = r.source.value, RELATIONS.get(r.type, r.type), r.target.value
        if r.type == "subdomain_of":
            subject, text, other = other, "has the subdomain", subject
        targets, evidence = grouped.setdefault((subject, text), ([], []))
        if other not in targets:
            targets.append(other)
        if r.evidence not in evidence:
            evidence.append(r.evidence)
    return [RelationRow(s, t, targets, evidence) for (s, t), (targets, evidence) in grouped.items()]


def _plural(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _limitations(item: Detail) -> list[str]:
    result = []
    if item.status == "cancelled":
        result.append("The investigation was cancelled, so it is incomplete.")
    elif item.status == "paused":
        result.append("The investigation is paused, so this report is provisional.")
    elif item.note:
        result.append(item.note)
    result += [f"“{t.title}” for {t.target} failed: {t.message}" for t in item.tasks if t.status == "failed"]
    if skipped := sum(t.status == "skipped" for t in item.tasks):
        result.append(f"{_plural(skipped, 'planned step was', 'planned steps were')} not run.")
    analysis = item.analysis
    if analysis and analysis.left_out:
        result.append(
            f"The AI could not consider {_plural(analysis.left_out, 'finding', 'findings')}, because "
            "its working memory was full."
        )
    if analysis and analysis.rejected:
        result.append(
            f"{_plural(analysis.rejected, 'AI statement was', 'AI statements were')} discarded, because "
            "the evidence did not back all of its details."
        )
    if any(e.topic == "location" for e in item.evidence):
        result.append("Estimated regions describe network equipment. They never show where a person lives.")
    result += [
        "Public sources can be incomplete, out of date or wrong.",
        "Only the listed sources were asked. Something missing here may still exist.",
    ]
    return result


def _assessment(item: Detail) -> list[str]:
    if not item.evidence:
        return ["There are no findings to assess."]
    level = Counter(e.confidence for e in item.evidence)
    checked = Counter(e.verification for e in item.evidence)
    lines = [
        f"{_plural(len(item.evidence), 'finding', 'findings')}: {level['high']} with high, "
        f"{level['medium']} with medium and {level['low']} with low confidence.",
        f"{checked['corroborated']} with a detail confirmed by a second source, {checked['disputed']} with a "
        f"detail another source disagrees on, "
        f"{checked['single_source']} not compared.",
    ]
    if any(c.origin == "ai" for c in item.conclusions):
        lines.append(
            "Conclusions of the AI are at most of medium confidence. The addresses, dates and numbers "
            "in them were checked against the evidence, but their meaning was not. Read the cited "
            "evidence before relying on one."
        )
    return lines


def build_report(item: Detail, now: datetime | None = None) -> Report:
    now = now or datetime.now(UTC)
    target_of = {t.id: t.label for t in item.tasks}
    order = list(dict.fromkeys(target_of.values()))
    summary = [c for c in item.conclusions if c.kind == "summary"]
    key_topics = ("registration", "network", "certificates")
    facts = [next((e.statement for e in item.evidence if e.topic == t), "") for t in key_topics]
    names = {f.id: f.name for f in item.files}
    ran = Counter((t.title, t.contacts) for t in item.tasks if t.status == "done")
    return Report(
        item=item,
        created=now.strftime("%Y-%m-%d %H:%M UTC"),
        version=__version__,
        summary=summary,
        summary_by_ai=bool(summary),
        facts=[f for f in facts if f],
        findings=[
            (target, found)
            for target in order
            if (found := [e for e in item.evidence if target_of[e.task_id] == target])
        ],
        methods=[(title, contacts, times) for (title, contacts), times in ran.items()],
        relations=_relations(item),
        timeline=timeline(item.evidence, now.date()),
        contradictions=[x for x in item.links if x.kind == "contradicts"],
        agreements=[x for x in item.links if x.kind == "supports"],
        conclusions=[c for c in item.conclusions if c.kind != "summary"],
        limitations=_limitations(item),
        assessment=_assessment(item),
        nature=NATURE,
        verification=VERIFICATION,
        starting=[
            names.get(p["value"], "@" + p["value"] if p["type"] == "username" else p["value"])
            for p in item.starting_points
        ],
        connections=[x for x in item.links if x.kind == "connects"],
    )
