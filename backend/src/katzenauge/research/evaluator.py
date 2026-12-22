"""Runs the internal steps: reads evidence from the database and saves what follows from it."""

from ipaddress import ip_address

from sqlalchemy import delete, select, update
from sqlalchemy.orm import selectinload

from ..ai.base import AIError
from ..ai.service import AIService
from ..db import Database
from ..files import text as reading
from ..files.store import FileStore
from ..identifiers import Identifier, NotUsable, parse
from ..models import Conclusion, Evidence, Investigation, Link
from ..modules.base import AIAccess, Reply
from ..net import SourceError
from ..settings_store import AISettings, SettingsStore
from .analyst import Analyst, EvidenceView, _room
from .compare import FoundLink, Item, compare, shared_accounts, shared_infrastructure, shared_mentions

MAX_CANDIDATES = 40


class _Access:
    """The local AI for module steps, with its errors turned into source errors."""

    def __init__(self, ai: AIService, settings: AISettings, vision: bool) -> None:
        self._ai, self._settings, self.vision = ai, settings, vision

    async def ask(
        self, system: str, user: str, reply: type[Reply], max_tokens: int, image: bytes | None = None
    ) -> Reply:
        try:
            return await self._ai.ask(self._settings, system, user, reply, max_tokens, image)
        except AIError as exc:
            raise SourceError(exc.message) from exc

    async def room(self) -> int:
        return _room(await self._ai.context_size(self._settings))


class Evaluator:
    def __init__(self, db: Database, settings: SettingsStore, ai: AIService, files: FileStore) -> None:
        self._db, self._settings, self._ai, self._files = db, settings, ai, files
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
                selectinload(Investigation.files),
            )
        )
        async with self._db.read() as session:
            return (await session.scalars(query)).one()

    async def ready_model(self) -> str | None:
        """The model to use, or None when the local AI is not ready."""
        settings = (await self._settings.load()).ai
        status = await self._ai.status(settings)
        return settings.model if status.state == "ready" else None

    async def abilities(self) -> set[str]:
        """What the local AI can do right now: nothing, "text", or "text" and "vision"."""
        settings = (await self._settings.load()).ai
        status = await self._ai.status(settings)
        if status.state != "ready":
            return set()
        return {"text", "vision"} if status.vision else {"text"}

    async def access(self) -> AIAccess | None:
        abilities = await self.abilities()
        if not abilities:
            return None
        return _Access(self._ai, (await self._settings.load()).ai, "vision" in abilities)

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
        labels = {f.id: f.name for f in item.files}
        items = [
            Item(
                e.id,
                e.number,
                e.source_name,
                targets[e.task_id],
                frozenset(triples.get(e.id, ())),
                labels.get(targets[e.task_id], targets[e.task_id]),
            )
            for e in item.evidence
        ]
        duplicates = self._duplicates(item, items)
        copies = {frozenset((d.first.target, d.second.target)) for d in duplicates}
        # Two copies of one text share every mention, which says nothing new.
        mentions = [
            m for m in shared_mentions(items) if frozenset((m.first.target, m.second.target)) not in copies
        ]
        links = compare(items) + mentions + duplicates
        shared = shared_infrastructure(items) + shared_accounts(items)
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
                    kind=s.kind,
                    origin="rule",
                    statement=s.statement,
                    detail=s.detail,
                    evidence_numbers=list(s.evidence),
                    confidence=s.confidence,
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
        connected = sum(link.kind == "connects" for link in links)
        message = (
            f"{len(links) - against - connected} agreements and {against} contradictions between sources."
        )
        return message + (f" {connected} connections between files or pages." if connected else "")

    def _duplicates(self, item: Investigation, items: list[Item]) -> list[FoundLink]:
        """Documents and pages that share most of their text."""
        first: dict[str, Item] = {}
        for entry in items:
            first.setdefault(entry.target, entry)
        texts = {
            f.id: reading.shingles(self._files.text(f))
            for f in item.files
            if f.kind == "document" and f.id in first
        }
        pages = {t.target for t in item.tasks if t.target_type == "page" and t.target in first}
        texts |= {url: reading.shingles(self._files.page_text(url)) for url in pages}
        found = []
        names = sorted(texts)
        for index, a in enumerate(names):
            for b in names[index + 1 :]:
                share = reading.overlap(texts[a], texts[b])
                if share >= 0.5:
                    found.append(
                        FoundLink(
                            "connects",
                            f"{first[a].label} and {first[b].label} are {share:.0%} the same text",
                            "One is probably a copy or a changed version of the other.",
                            first[a],
                            first[b],
                        )
                    )
        return found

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
        """Discovered domains, addresses, pages and usernames that were not examined yet."""
        # The registration of a parent domain is looked up without examining that domain itself.
        examined = {t.target for t in item.tasks if t.step != "domain.registration"}
        examined |= {p["value"] for p in item.starting_points}
        roots = [p["value"] for p in item.starting_points if p["type"] == "domain"]
        found: list[Identifier] = []
        for entity in item.entities:
            try:
                if entity.type == "ip":
                    target = parse(str(ip_address(entity.value)))
                elif entity.type == "domain":
                    target = parse(entity.value)
                elif entity.type == "url":
                    target = parse(entity.value)
                    if target.type != "page":
                        continue
                elif entity.type == "username":
                    target = parse(f"@{entity.value}")
                else:
                    continue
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
