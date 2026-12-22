"""Runs investigations in the background.

The database is the single source of truth: every change of state is saved before anyone is
told about it. That makes progress honest, and lets an investigation continue after a restart.
"""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import delete, func, select, update

from ..ai.base import AIError
from ..audit import AuditLog
from ..db import Database, utcnow
from ..files.store import FileStore
from ..identifiers import Identifier
from ..logs import LOGGER
from ..models import Entity, Evidence, Investigation, Relation, StoredFile, Task, investigation_files
from ..modules.base import Context, EntityRef, Result
from ..modules.registry import STEPS, missing, steps_for
from ..net import DnsClient, GuardedClient, SourceError, SourceUnavailable
from ..settings_store import ResearchSettings, SettingsStore
from .evaluator import Evaluator
from .internal import ANALYSIS, COMPARE, FOLLOW_UP, INTERNAL

PARALLEL = 3
ATTEMPTS = 3
LONGEST_WAIT = 60.0
UNFINISHED = ("pending", "running", "waiting")
#: Steps that belong to collecting, which the limits apply to. The closing steps always run.
COLLECTING = [*STEPS, FOLLOW_UP]


class NotPossible(Exception):
    """The requested change does not fit the current state."""


@dataclass
class _Run:
    task: asyncio.Task[None] | None = None
    stop: Literal["pause", "cancel"] | None = None
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    #: Set for good once the user pauses, so that steps stop waiting for another attempt.
    halt: asyncio.Event = field(default_factory=asyncio.Event)


class Engine:
    def __init__(
        self,
        db: Database,
        settings: SettingsStore,
        audit: AuditLog,
        http: GuardedClient,
        dns: DnsClient,
        evaluator: Evaluator,
        files: FileStore,
        delay: Callable[[int], float] = lambda attempt: 3.0 * attempt,
    ) -> None:
        self._db, self._settings, self._audit = db, settings, audit
        self._http, self._dns, self._delay = http, dns, delay
        self._evaluator, self._files = evaluator, files
        self._runs: dict[str, _Run] = {}
        self._listeners: dict[str, set[asyncio.Event]] = {}

    # --- life cycle -----------------------------------------------------------

    async def recover(self) -> None:
        """Turn investigations that were cut off into paused ones."""
        async with self._db.write() as session:
            await session.execute(
                update(Task).where(Task.status.in_(("running", "waiting"))).values(status="pending")
            )
            await session.execute(
                update(Investigation)
                .where(Investigation.status.in_(("running", "pausing")))
                .values(status="paused", note="Katzenauge was closed. Continue when you are ready.")
            )

    async def close(self) -> None:
        running = [run.task for run in self._runs.values() if run.task]
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        await self.recover()

    async def create(
        self,
        *,
        name: str,
        objective: str,
        targets: list[Identifier],
        scope: str,
        skipped: list[str],
        limits: ResearchSettings,
        purpose: str | None = None,
    ) -> str:
        identifier = uuid.uuid4().hex
        wanted = [i for i in INTERNAL.values() if i.uses_ai and i.id not in skipped]
        model = await self._evaluator.ready_model() if wanted else None
        async with self._db.write() as session:
            item = Investigation(
                id=identifier,
                name=name,
                objective=objective,
                scope=scope,
                status="paused",
                starting_points=[t.model_dump() for t in targets],
                skipped_steps=skipped,
                limits=limits.model_dump(),
                files=list(
                    await session.scalars(
                        select(StoredFile).where(
                            StoredFile.id.in_([t.value for t in targets if t.type in ("document", "image")])
                        )
                    )
                ),
                use_ai=model is not None,
                purpose=purpose,
                ai_model=model,
            )
            session.add(item)
        added = await self._add_steps(identifier, targets, depth=1)
        if not added:
            await self.delete(identifier)
            raise NotPossible("Choose at least one step that can run.")
        closing = [COMPARE]
        if model is not None:
            closing += [i.id for i in wanted if i.id != FOLLOW_UP or limits.max_depth > 1]
        await self._add_internal(identifier, closing)
        await self._audit.record("investigation.created", id=identifier, purpose=purpose)
        await self.resume(identifier)
        return identifier

    async def _set(self, identifier: str, **values: object) -> None:
        async with self._db.write() as session:
            await session.execute(
                update(Investigation).where(Investigation.id == identifier).values(**values)
            )
        self._notify(identifier)

    async def _status(self, identifier: str) -> str:
        async with self._db.session() as session:
            status = await session.scalar(select(Investigation.status).where(Investigation.id == identifier))
        if status is None:
            raise KeyError(identifier)
        return status

    async def resume(self, identifier: str) -> None:
        if await self._status(identifier) != "paused" or identifier in self._runs:
            raise NotPossible("Only a paused investigation can continue.")
        run = self._runs[identifier] = _Run()
        await self._set(identifier, status="running", note=None, finished_at=None)
        run.task = asyncio.create_task(self._run(identifier, run))

    async def pause(self, identifier: str) -> None:
        run = self._runs.get(identifier)
        if await self._status(identifier) != "running" or run is None:
            raise NotPossible("Only a running investigation can be paused.")
        run.stop = "pause"
        run.halt.set()
        await self._set(identifier, status="pausing")
        run.wake.set()

    async def cancel(self, identifier: str) -> None:
        status = await self._status(identifier)
        run = self._runs.get(identifier)
        if run is not None and run.task is not None:
            run.stop = "cancel"
            run.wake.set()
            await asyncio.wait([run.task])
        elif status == "paused":
            await self._finish(identifier, "cancelled", "You cancelled this investigation.")
        else:
            raise NotPossible("This investigation has already ended.")

    async def retry(self, identifier: str) -> None:
        """Run failed steps again."""
        if await self._status(identifier) not in {"completed", "paused"}:
            raise NotPossible("Wait until the investigation has ended.")
        async with self._db.write() as session:
            failed = (Task.investigation_id == identifier) & (Task.status == "failed")
            count = await session.scalar(select(func.count()).select_from(Task).where(failed))
            if not count:
                raise NotPossible("No step has failed.")
            await session.execute(
                update(Task).where(failed).values(status="pending", message=None, attempts=0)
            )
            # What was concluded from the old findings has to be done again.
            await session.execute(
                update(Task)
                .where(Task.investigation_id == identifier, Task.step.in_((COMPARE, ANALYSIS)))
                .values(status="pending", message=None, attempts=0)
            )
            await session.execute(
                update(Investigation)
                .where(Investigation.id == identifier)
                # A new attempt gets a new time allowance.
                .values(status="paused", active_seconds=0)
            )
        await self.resume(identifier)

    async def abilities(self) -> set[str]:
        return await self._evaluator.abilities()

    async def analyse(self, identifier: str) -> None:
        """Compare the findings and let the AI write the summary, for the first time or again."""
        if await self._status(identifier) not in {"completed", "cancelled"}:
            raise NotPossible("Wait until the investigation has ended.")
        try:
            model = await self._evaluator.require_ready()
        except AIError as exc:
            raise NotPossible(exc.message) from exc
        async with self._db.write() as session:
            await session.execute(
                delete(Task).where(Task.investigation_id == identifier, Task.step.in_((COMPARE, ANALYSIS)))
            )
        await self._add_internal(identifier, [COMPARE, ANALYSIS])
        await self._set(identifier, status="paused", use_ai=True, ai_model=model)
        await self.resume(identifier)

    async def delete(self, identifier: str) -> None:
        await self._status(identifier)
        run = self._runs.get(identifier)
        if run is not None and run.task is not None:
            run.task.cancel()
            await asyncio.wait([run.task])
        async with self._db.session() as session:
            owned = list(
                await session.scalars(
                    select(investigation_files.c.file_id).where(
                        investigation_files.c.investigation_id == identifier
                    )
                )
            )
        async with self._db.write() as session:
            item = await session.get(Investigation, identifier)
            if item is not None:
                for name in ("links", "conclusions", "relations", "evidence", "entities", "tasks"):
                    await session.refresh(item, [name])
                await session.delete(item)
        await self._files.release(owned)
        await self._files.prune_pages()
        self._notify(identifier)

    # --- telling the interface ------------------------------------------------

    def _notify(self, identifier: str) -> None:
        for event in self._listeners.get(identifier, ()):
            event.set()

    async def changes(self, identifier: str) -> AsyncIterator[bool]:
        """Yields True after changes, and False now and then to keep the connection alive."""
        event = asyncio.Event()
        event.set()
        self._listeners.setdefault(identifier, set()).add(event)
        try:
            while True:
                try:
                    async with asyncio.timeout(15):
                        await event.wait()
                except TimeoutError:
                    yield False
                else:
                    event.clear()
                    yield True
                    await asyncio.sleep(0.2)  # several quick changes become one message
        finally:
            listeners = self._listeners[identifier]
            listeners.discard(event)
            if not listeners:
                del self._listeners[identifier]

    # --- running ----------------------------------------------------------------

    async def _run(self, identifier: str, run: _Run) -> None:
        try:
            await self._work(identifier, run)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            LOGGER.error("investigation.failed", exc_info=exc, extra={"data": {"id": identifier}})
            await self._set(
                identifier,
                status="paused",
                note="Something went wrong inside Katzenauge. The log file has the details.",
            )
        finally:
            del self._runs[identifier]

    async def _work(self, identifier: str, run: _Run) -> None:
        async with self._db.session() as session:
            item = await session.get_one(Investigation, identifier)
        limits = ResearchSettings.model_validate(item.limits)
        used = item.active_seconds
        started = time.monotonic()
        keys = (await self._settings.load()).sources
        context = Context(self._http, self._dns, keys, self._files, await self._evaluator.access())
        #: Running steps, and whether each is an internal one.
        active: dict[asyncio.Task[None], bool] = {}
        note: str | None = None
        try:
            while (seen := run.stop) != "cancel":
                left = limits.max_minutes * 60 - used - (time.monotonic() - started)
                collecting = await self._open_steps(identifier, COLLECTING)
                if collecting and note is None:
                    if left <= 0:
                        note = f"Stopped searching at the time limit of {limits.max_minutes} minutes."
                        await _stop(active)
                        await self._skip(identifier, UNFINISHED, note)
                    elif await self._source_count(identifier) >= limits.max_sources:
                        note = f"Stopped searching at the limit of {limits.max_sources} sources."
                if note is not None:
                    await self._skip(identifier, ("pending",), note)
                if run.stop == "pause" and any(active.values()):
                    await _stop(active)  # an answer from the AI can take minutes
                if run.stop is None:
                    for task_id, internal in await self._claim(identifier, PARALLEL - len(active)):
                        job = (
                            self._run_internal(task_id)
                            if internal
                            else self._run_step(context, task_id, run.halt)
                        )
                        active[asyncio.create_task(job)] = internal
                if not active:
                    break
                run.wake.clear()
                if run.stop != seen:  # the user acted just now
                    continue
                waker = asyncio.create_task(run.wake.wait())
                done, _ = await asyncio.wait(
                    {*active, waker},
                    timeout=max(left, 0) if collecting and note is None else None,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                waker.cancel()
                for finished in [task for task in active if task in done]:
                    del active[finished]
                    finished.result()
        finally:
            await _stop(active)
            used += time.monotonic() - started
            await self._set(identifier, active_seconds=used)

        if run.stop == "cancel":
            await self._finish(identifier, "cancelled", "You cancelled this investigation.")
        elif run.stop == "pause" and await self._open_steps(identifier):
            async with self._db.write() as session:
                await session.execute(
                    update(Task)
                    .where(Task.investigation_id == identifier, Task.status.in_(UNFINISHED))
                    .values(status="pending")
                )
            await self._set(identifier, status="paused", note=note)
        else:
            await self._finish(identifier, "completed", note)

    async def _skip(self, identifier: str, states: tuple[str, ...], note: str) -> None:
        async with self._db.write() as session:
            await session.execute(
                update(Task)
                .where(
                    Task.investigation_id == identifier,
                    Task.step.in_(COLLECTING),
                    Task.status.in_(states),
                )
                .values(status="skipped", message=note, finished_at=utcnow())
            )
        self._notify(identifier)

    async def _finish(self, identifier: str, status: str, note: str | None) -> None:
        async with self._db.write() as session:
            await session.execute(
                update(Task)
                .where(Task.investigation_id == identifier, Task.status.in_(UNFINISHED))
                .values(status="skipped", message=note, finished_at=utcnow())
            )
        await self._set(identifier, status=status, note=note, finished_at=utcnow())
        await self._audit.record(f"investigation.{status}", id=identifier)

    async def _open_steps(self, identifier: str, steps: list[str] | None = None) -> int:
        query = (
            select(func.count())
            .select_from(Task)
            .where(Task.investigation_id == identifier, Task.status.in_(UNFINISHED))
        )
        if steps is not None:
            query = query.where(Task.step.in_(steps))
        async with self._db.session() as session:
            return await session.scalar(query) or 0

    async def _source_count(self, identifier: str) -> int:
        """Different places that supplied evidence so far."""
        place = func.coalesce(Evidence.source_url, Evidence.source_name)
        query = select(func.count(place.distinct())).where(Evidence.investigation_id == identifier)
        async with self._db.session() as session:
            return await session.scalar(query) or 0

    async def _claim(self, identifier: str, count: int) -> list[tuple[int, bool]]:
        """Mark the next steps as running. Returns their ids and whether they are internal."""
        async with self._db.write() as session:
            query = select(Task).where(Task.investigation_id == identifier, Task.status.in_(UNFINISHED))
            open_tasks = list(await session.scalars(query.order_by(Task.depth, Task.id)))
            lookups = [t for t in open_tasks if t.step in STEPS]
            if lookups:
                # A step waits while the step it builds on is still open for the same target.
                unfinished = {(t.step, t.target) for t in lookups}
                ready = [
                    t
                    for t in lookups
                    if t.status == "pending" and (STEPS[t.step].after, t.target) not in unfinished
                ]
                chosen = ready[: max(count, 0)]
            else:  # internal steps need all findings, so they wait for the lookups
                chosen = sorted(open_tasks, key=lambda t: INTERNAL[t.step].rank)[:1]
                chosen = [t for t in chosen if t.status == "pending"]
            for task in chosen:
                task.status, task.started_at, task.message = "running", utcnow(), None
        if chosen:
            self._notify(identifier)
        return [(t.id, t.step in INTERNAL) for t in chosen]

    async def _update_task(self, task: Task, **values: object) -> None:
        async with self._db.write() as session:
            await session.execute(update(Task).where(Task.id == task.id).values(**values))
        self._notify(task.investigation_id)

    async def _run_step(self, context: Context, task_id: int, halt: asyncio.Event) -> None:
        async with self._db.session() as session:
            task = await session.get_one(Task, task_id)
        step = STEPS[task.step]
        message = ""
        for attempt in range(1, ATTEMPTS + 1):
            await self._update_task(task, status="running", attempts=attempt, message=None)
            try:
                async with asyncio.timeout(step.timeout_seconds):
                    result = await step.run(context, task.target)
            except (SourceUnavailable, TimeoutError) as exc:
                message = str(exc) or "The source took too long to answer."
                wait = getattr(exc, "retry_after", None) or self._delay(attempt)
                if wait > LONGEST_WAIT:
                    message += f" It asks to wait {wait / 60:.0f} minutes. Try again later."
                    break
                if attempt < ATTEMPTS:
                    await self._update_task(task, status="waiting", message=f"{message} Trying again.")
                    try:
                        async with asyncio.timeout(wait):
                            await halt.wait()
                    except TimeoutError:
                        continue
                    await self._update_task(task, status="pending", message=None)
                    return
            except SourceError as exc:
                message = str(exc)
                break
            except Exception as exc:
                LOGGER.error("step.failed", exc_info=exc, extra={"data": {"step": step.id}})
                message = "The answer had an unexpected form and could not be used."
                break
            else:
                await self._store(task, result)
                return
        LOGGER.warning("step.gave_up", extra={"data": {"step": step.id, "reason": message}})
        await self._update_task(task, status="failed", message=message, finished_at=utcnow())

    async def _run_internal(self, task_id: int) -> None:
        async with self._db.session() as session:
            task = await session.get_one(Task, task_id)
        owner = task.investigation_id
        await self._update_task(task, status="running", attempts=task.attempts + 1)
        try:
            if task.step == COMPARE:
                message = await self._evaluator.compare(owner)
            elif task.step == ANALYSIS:
                message = await self._evaluator.analyse(owner)
            else:
                message = await self._look_further(task)
        except AIError as exc:
            LOGGER.warning("ai.failed", extra={"data": {"step": task.step, "code": exc.code}})
            await self._update_task(task, status="failed", message=exc.message, finished_at=utcnow())
        except Exception as exc:
            LOGGER.error("step.failed", exc_info=exc, extra={"data": {"step": task.step}})
            await self._update_task(
                task,
                status="failed",
                finished_at=utcnow(),
                message="Something went wrong inside Katzenauge. The log file has the details.",
            )
        else:
            await self._update_task(task, status="done", message=message, finished_at=utcnow())

    async def _look_further(self, task: Task) -> str:
        """Let the AI pick further targets, one level deeper than everything so far."""
        owner = task.investigation_id
        async with self._db.session() as session:
            item = await session.get_one(Investigation, owner)
            deepest = await session.scalar(
                select(func.max(Task.depth)).where(Task.investigation_id == owner, Task.step.in_(list(STEPS)))
            )
        depth, allowed = (deepest or 0) + 1, item.limits["max_depth"]
        if depth > allowed:
            return f"The depth limit of {allowed} is reached."
        chosen = await self._evaluator.follow_up(owner)
        if not chosen:
            return "The AI found no further target that would help."
        if not await self._add_steps(owner, [target for target, _ in chosen], depth):
            return "The AI suggested more targets, but the limit for steps is reached."
        if depth < allowed:
            await self._add_internal(owner, [FOLLOW_UP], int(task.target.split()[-1]) + 1)
        return "Chosen by the AI: " + " ".join(f"{t.value} ({reason})" for t, reason in chosen)

    async def _add_internal(self, identifier: str, steps: list[str], number: int = 1) -> None:
        async with self._db.write() as session:
            session.add_all(
                Task(
                    investigation_id=identifier,
                    step=step,
                    target_type="all",
                    depth=0,
                    target=f"Round {number}" if step == FOLLOW_UP else "All findings",
                    status="pending",
                    attempts=0,
                )
                for step in steps
            )

    # --- saving results -----------------------------------------------------------

    async def _store(self, task: Task, result: Result) -> None:
        """Save findings and mark the step done in one transaction."""
        owner = task.investigation_id
        # First, so that an interruption repeats this step instead of losing its follow-ups.
        await self._add_steps(owner, result.follow_ups, task.depth + 1)
        async with self._db.write() as session:
            last = await session.scalar(
                select(func.max(Evidence.number)).where(Evidence.investigation_id == owner)
            )
            number = last or 0
            known: dict[EntityRef, Entity] = {}

            async def entity(ref: EntityRef) -> Entity:
                if ref not in known:
                    row = await session.scalar(
                        select(Entity).where(
                            Entity.investigation_id == owner,
                            Entity.type == ref.type,
                            Entity.value == ref.value,
                        )
                    )
                    if row is None:
                        row = Entity(investigation_id=owner, type=ref.type, value=ref.value)
                        session.add(row)
                    known[ref] = row
                return known[ref]

            for finding in result.findings:
                number += 1
                values = finding.model_dump(exclude={"entities", "relations"})
                evidence = Evidence(
                    investigation_id=owner,
                    task_id=task.id,
                    number=number,
                    verification="single_source",
                    **values,
                )
                evidence.entities = [await entity(r) for r in dict.fromkeys(finding.entities)]
                session.add(evidence)
                pairs = [
                    (await entity(r.source), await entity(r.target), r.type)
                    for r in dict.fromkeys(finding.relations)
                ]
                await session.flush()
                session.add_all(
                    Relation(
                        investigation_id=owner,
                        evidence_id=evidence.id,
                        source_id=a.id,
                        target_id=b.id,
                        type=kind,
                    )
                    for a, b, kind in pairs
                )
            await session.execute(
                update(Task)
                .where(Task.id == task.id)
                .values(status="done", message=result.note, finished_at=utcnow())
            )
        self._notify(owner)

    async def _add_steps(self, identifier: str, targets: list[Identifier], depth: int) -> int:
        """Queue steps for targets. Repeated ones and those beyond the limits are left out."""
        keys = (await self._settings.load()).sources
        abilities = await self._evaluator.abilities()
        added = 0
        async with self._db.write() as session:
            item = await session.get_one(Investigation, identifier)
            limits = ResearchSettings.model_validate(item.limits)
            if depth > limits.max_depth:
                return 0
            existing = {
                (step, target)
                for step, target in await session.execute(
                    select(Task.step, Task.target).where(
                        Task.investigation_id == identifier, Task.step.in_(list(STEPS))
                    )
                )
            }
            for target in targets:
                for step in steps_for(target, item.scope):
                    aim = step.aim(target.value)
                    key = (step.id, aim)
                    if (
                        key in existing
                        or step.id in item.skipped_steps
                        or missing(step, keys, abilities)
                        or len(existing) >= limits.max_tasks
                    ):
                        continue
                    existing.add(key)
                    added += 1
                    session.add(
                        Task(
                            investigation_id=identifier,
                            step=step.id,
                            target_type=target.type,
                            target=aim,
                            depth=depth,
                            status="pending",
                            attempts=0,
                        )
                    )
        return added


async def _stop(active: dict[asyncio.Task[None], bool]) -> None:
    for task in active:
        task.cancel()
    await asyncio.gather(*active, return_exceptions=True)
    active.clear()
