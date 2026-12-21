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

from sqlalchemy import func, select, update

from ..audit import AuditLog
from ..db import Database, utcnow
from ..identifiers import Identifier
from ..logs import LOGGER
from ..models import Entity, Evidence, Investigation, Relation, Task
from ..modules.base import Context, EntityRef, Result
from ..modules.registry import STEPS, has_key, steps_for
from ..net import DnsClient, GuardedClient, SourceError, SourceUnavailable
from ..settings_store import ResearchSettings, SettingsStore

PARALLEL = 3
ATTEMPTS = 3
LONGEST_WAIT = 60.0
UNFINISHED = ("pending", "running", "waiting")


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
        delay: Callable[[int], float] = lambda attempt: 3.0 * attempt,
    ) -> None:
        self._db, self._settings, self._audit = db, settings, audit
        self._http, self._dns, self._delay = http, dns, delay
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
    ) -> str:
        identifier = uuid.uuid4().hex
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
            )
            session.add(item)
        added = await self._add_steps(identifier, targets, depth=1)
        if not added:
            await self.delete(identifier)
            raise NotPossible("Choose at least one step that can run.")
        await self._audit.record("investigation.created", id=identifier)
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
            await session.execute(
                update(Investigation)
                .where(Investigation.id == identifier)
                # A new attempt gets a new time allowance.
                .values(status="paused", active_seconds=0)
            )
        await self.resume(identifier)

    async def delete(self, identifier: str) -> None:
        await self._status(identifier)
        run = self._runs.get(identifier)
        if run is not None and run.task is not None:
            run.task.cancel()
            await asyncio.wait([run.task])
        async with self._db.write() as session:
            item = await session.get(Investigation, identifier)
            if item is not None:
                for name in ("relations", "evidence", "entities", "tasks"):
                    await session.refresh(item, [name])
                await session.delete(item)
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
        context = Context(self._http, self._dns, keys)
        active: set[asyncio.Task[None]] = set()
        limit_note: str | None = None
        try:
            while True:
                left = limits.max_minutes * 60 - used - (time.monotonic() - started)
                if left <= 0:
                    limit_note = f"Stopped at the time limit of {limits.max_minutes} minutes."
                    break
                if run.stop == "cancel":
                    break
                if run.stop is None and limit_note is None:
                    if await self._source_count(identifier) >= limits.max_sources:
                        limit_note = f"Stopped at the limit of {limits.max_sources} sources."
                    else:
                        for task_id in await self._claim(identifier, PARALLEL - len(active)):
                            active.add(asyncio.create_task(self._run_step(context, task_id, run.halt)))
                if not active:
                    break
                run.wake.clear()
                waker = asyncio.create_task(run.wake.wait())
                done, _ = await asyncio.wait(
                    {*active, waker}, timeout=left, return_when=asyncio.FIRST_COMPLETED
                )
                waker.cancel()
                for finished in done - {waker}:
                    active.discard(finished)
                    finished.result()
        finally:
            for task in active:
                task.cancel()
            await asyncio.gather(*active, return_exceptions=True)
            used += time.monotonic() - started
            await self._set(identifier, active_seconds=used)

        if run.stop == "cancel":
            await self._finish(identifier, "cancelled", "You cancelled this investigation.")
        elif run.stop == "pause" and await self._open_steps(identifier) and limit_note is None:
            async with self._db.write() as session:
                await session.execute(
                    update(Task)
                    .where(Task.investigation_id == identifier, Task.status.in_(UNFINISHED))
                    .values(status="pending")
                )
            await self._set(identifier, status="paused", note=None)
        else:
            await self._finish(identifier, "completed", limit_note)

    async def _finish(self, identifier: str, status: str, note: str | None) -> None:
        async with self._db.write() as session:
            await session.execute(
                update(Task)
                .where(Task.investigation_id == identifier, Task.status.in_(UNFINISHED))
                .values(status="skipped", message=note, finished_at=utcnow())
            )
        await self._set(identifier, status=status, note=note, finished_at=utcnow())
        await self._audit.record(f"investigation.{status}", id=identifier)

    async def _open_steps(self, identifier: str) -> int:
        query = (
            select(func.count())
            .select_from(Task)
            .where(Task.investigation_id == identifier, Task.status.in_(UNFINISHED))
        )
        async with self._db.session() as session:
            return await session.scalar(query) or 0

    async def _source_count(self, identifier: str) -> int:
        """Different places that supplied evidence so far."""
        place = func.coalesce(Evidence.source_url, Evidence.source_name)
        query = select(func.count(place.distinct())).where(Evidence.investigation_id == identifier)
        async with self._db.session() as session:
            return await session.scalar(query) or 0

    async def _claim(self, identifier: str, count: int) -> list[int]:
        async with self._db.write() as session:
            query = (
                select(Task)
                .where(Task.investigation_id == identifier, Task.status == "pending")
                .order_by(Task.depth, Task.id)
                .limit(count)
            )
            tasks = list(await session.scalars(query)) if count > 0 else []
            for task in tasks:
                task.status, task.started_at, task.message = "running", utcnow(), None
        if tasks:
            self._notify(identifier)
        return [task.id for task in tasks]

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
                    # Cross-checking against other sources arrives in stage 3.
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
        added = 0
        async with self._db.write() as session:
            item = await session.get_one(Investigation, identifier)
            limits = ResearchSettings.model_validate(item.limits)
            if depth > limits.max_depth:
                return 0
            existing = {
                (step, target)
                for step, target in await session.execute(
                    select(Task.step, Task.target).where(Task.investigation_id == identifier)
                )
            }
            for target in targets:
                for step in steps_for(target, item.scope):
                    key = (step.id, target.value)
                    if (
                        key in existing
                        or step.id in item.skipped_steps
                        or not has_key(step, keys)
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
                            target=target.value,
                            depth=depth,
                            status="pending",
                            attempts=0,
                        )
                    )
        return added
