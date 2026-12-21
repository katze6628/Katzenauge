"""Runs the internal steps: reads evidence from the database and saves what follows from it."""

from ipaddress import ip_address

from sqlalchemy import delete, select, update
from sqlalchemy.orm import selectinload

from ..ai.base import AIError
from ..ai.service import AIService
from ..db import Database
from ..identifiers import Identifier, NotUsable, parse
from ..models import Conclusion, Evidence, Investigation, Link
from ..settings_store import SettingsStore
from .analyst import Analyst, EvidenceView
from .compare import Item, compare, shared_infrastructure

MAX_CANDIDATES = 40


class Evaluator:
    def __init__(self, db: Database, settings: SettingsStore, ai: AIService) -> None:
        self._db, self._settings, self._ai = db, settings, ai
        self._analyst = Analyst(ai)

    async def _load(self, identifier: str) -> Investigation:
        query = (
            select(Investigation)
            .where(Investigation.id == identifier)
            .options(
                selectinload(Investigation.tasks),
                selectinload(Investigation.evidence),
                selectinload(Investigation.entities),
                selectinload(Investigation.relations),
                selectinload(Investigation.links),
            )
        )
        async with self._db.read() as session:
            return (await session.scalars(query)).one()

    async def ready_model(self) -> str | None:
        """The model to use, or None when the local AI is not ready."""
        settings = (await self._settings.load()).ai
        status = await self._ai.status(settings)
        return settings.model if status.state == "ready" else None

    async def require_ready(self) -> str:
        settings = (await self._settings.load()).ai
        status = await self._ai.status(settings)
        if status.state != "ready" or settings.model is None:
            raise AIError(status.state, status.message)
        return settings.model

    # --- comparison -------------------------------------------------------------

    async def compare(self, identifier: str) -> str:
        item = await self._load(identifier)
        names = {e.id: e.value for e in item.entities}
        targets = {t.id: t.target for t in item.tasks}
        triples: dict[int, set[tuple[str, str, str]]] = {}
        for r in item.relations:
            triples.setdefault(r.evidence_id, set()).add((names[r.source_id], r.type, names[r.target_id]))
        items = [
            Item(e.id, e.number, e.source_name, targets[e.task_id], frozenset(triples.get(e.id, ())))
            for e in item.evidence
        ]
        links, shared = compare(items), shared_infrastructure(items)
        agreed = {i.id for link in links if link.kind == "supports" for i in (link.first, link.second)}
        disputed = {i.id for link in links if link.kind == "contradicts" for i in (link.first, link.second)}
        async with self._db.write() as session:
            await session.execute(delete(Link).where(Link.investigation_id == identifier))
            await session.execute(
                delete(Conclusion).where(
                    Conclusion.investigation_id == identifier, Conclusion.origin == "rule"
                )
            )
            session.add_all(
                Link(
                    investigation_id=identifier,
                    kind=link.kind,
                    title=link.title,
                    explanation=link.explanation,
                    first_id=link.first.id,
                    second_id=link.second.id,
                )
                for link in links
            )
            session.add_all(
                Conclusion(
                    investigation_id=identifier,
                    kind="hypothesis",
                    origin="rule",
                    statement=s.statement,
                    detail=s.detail,
                    evidence_numbers=list(s.evidence),
                    confidence="low",
                )
                for s in shared
            )
            for state, ids in (
                ("single_source", {i.id for i in items} - agreed - disputed),
                ("corroborated", agreed - disputed),
                ("disputed", disputed),
            ):
                await session.execute(update(Evidence).where(Evidence.id.in_(ids)).values(verification=state))
        against = sum(link.kind == "contradicts" for link in links)
        return f"{len(links) - against} agreements and {against} contradictions between sources."

    # --- AI -------------------------------------------------------------------------

    @staticmethod
    def _views(item: Investigation) -> list[EvidenceView]:
        targets = {t.id: t.target for t in item.tasks}
        starting = [p["value"] for p in item.starting_points]
        views = [
            EvidenceView(e.number, targets[e.task_id], e.statement, e.excerpt, e.nature, e.confidence)
            for e in item.evidence
        ]
        # If not everything fits, the starting points matter most.
        return sorted(views, key=lambda v: (v.target not in starting, v.number))

    @staticmethod
    def candidates(item: Investigation) -> dict[str, Identifier]:
        """Discovered domains and addresses that were not examined yet."""
        # The registration of a parent domain is looked up without examining that domain itself.
        examined = {t.target for t in item.tasks if t.step != "domain.registration"}
        examined |= {p["value"] for p in item.starting_points}
        roots = [p["value"] for p in item.starting_points if p["type"] == "domain"]
        found = []
        for entity in item.entities:
            if entity.type not in {"domain", "ip"}:
                continue
            try:
                target = parse(str(ip_address(entity.value)) if entity.type == "ip" else entity.value)
            except (NotUsable, ValueError):
                continue
            if target.value not in examined and target not in found:
                found.append(target)
        found.sort(key=lambda t: not any(t.value.endswith(f".{root}") for root in roots))
        return {t.value: t for t in found[:MAX_CANDIDATES]}

    async def follow_up(self, identifier: str) -> list[tuple[Identifier, str]]:
        item = await self._load(identifier)
        candidates = self.candidates(item)
        if not candidates or not item.evidence:
            return []
        settings = (await self._settings.load()).ai
        return await self._analyst.follow_up(settings, item.objective, self._views(item), candidates)

    async def analyse(self, identifier: str) -> str:
        item = await self._load(identifier)
        settings = (await self._settings.load()).ai
        if not item.evidence:
            return "There was no evidence to summarize."
        outcome = await self._analyst.analyse(
            settings, item.objective, self._views(item), [f"{x.title}. {x.explanation}" for x in item.links]
        )
        async with self._db.write() as session:
            await session.execute(
                delete(Conclusion).where(Conclusion.investigation_id == identifier, Conclusion.origin == "ai")
            )
            session.add_all(
                Conclusion(
                    investigation_id=identifier,
                    kind=c.kind,
                    origin="ai",
                    statement=c.statement,
                    detail=c.detail,
                    evidence_numbers=list(c.evidence),
                    confidence=c.confidence,
                )
                for c in outcome.conclusions
            )
            await session.execute(
                update(Investigation)
                .where(Investigation.id == identifier)
                .values(
                    ai_model=settings.model,
                    analysis={
                        "open_questions": outcome.open_questions,
                        "rejected": outcome.rejected,
                        "left_out": outcome.left_out,
                    },
                )
            )
        if not outcome.conclusions:
            raise AIError(
                "nothing_usable",
                "No statement of the AI could be backed by the evidence, so none is shown. "
                "Try again or choose a larger model.",
            )
        parts = [f"{len(outcome.conclusions)} statements passed the evidence check."]
        if outcome.rejected:
            parts.append(f"{outcome.rejected} did not and were discarded.")
        if outcome.left_out:
            parts.append(f"{outcome.left_out} findings did not fit into the working memory of the AI.")
        return " ".join(parts)
