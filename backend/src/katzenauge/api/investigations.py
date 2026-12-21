"""HTTP endpoints for investigations."""

import re
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from .. import __version__
from ..models import Evidence, Investigation, Relation, Task
from ..modules.registry import STEPS
from ..research.engine import NotPossible
from ..research.plan import Plan, Scope, make_plan, read_targets
from ..settings_store import ResearchSettings
from .dependencies import Svc

router = APIRouter(prefix="/api/v1", tags=["investigations"])

UTCTime = Annotated[datetime, AfterValidator(lambda t: t.replace(tzinfo=UTC) if t.tzinfo is None else t)]
StartingPoints = Annotated[list[Annotated[str, Field(max_length=2000)]], Field(min_length=1, max_length=20)]


class PlanRequest(BaseModel):
    starting_points: StartingPoints
    scope: Scope = "full"


class CreateRequest(PlanRequest):
    name: str = Field(default="", max_length=120)
    objective: str = Field(default="", max_length=2000)
    skipped_steps: list[str] = Field(default=[], max_length=50)
    limits: ResearchSettings | None = None


class FromRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TaskOut(FromRow):
    id: int
    step: str
    title: str
    contacts: str
    target: str
    depth: int
    status: Literal["pending", "running", "waiting", "done", "failed", "skipped"]
    attempts: int
    message: str | None
    started_at: UTCTime | None
    finished_at: UTCTime | None


class EntityOut(FromRow):
    type: str
    value: str


class EvidenceOut(FromRow):
    id: str
    task_id: int
    topic: str
    statement: str
    meaning: str
    nature: str
    verification: str
    confidence: str
    reliability: str
    source_name: str
    source_url: str | None
    method: str
    excerpt: str
    retrieved_at: UTCTime
    entities: list[EntityOut]


class RelationOut(BaseModel):
    source: EntityOut
    type: str
    target: EntityOut
    evidence: str


class Summary(FromRow):
    id: str
    name: str
    objective: str
    starting_points: list[dict[str, str]]
    status: Literal["running", "pausing", "paused", "completed", "cancelled"]
    note: str | None
    created_at: UTCTime
    finished_at: UTCTime | None
    evidence_count: int
    steps_total: int
    steps_ended: int
    steps_failed: int


class Detail(Summary):
    scope: str
    limits: ResearchSettings
    skipped_steps: list[str]
    active_seconds: float
    tasks: list[TaskOut]
    evidence: list[EvidenceOut]
    relations: list[RelationOut]


class RecentEvidence(BaseModel):
    investigation_id: str
    investigation_name: str
    id: str
    statement: str
    retrieved_at: UTCTime


def evidence_id(number: int) -> str:
    return f"E-{number:03}"


def _columns(row: Any) -> dict[str, Any]:
    return {c.key: getattr(row, c.key) for c in row.__table__.columns}


def _not_found() -> HTTPException:
    return HTTPException(
        404, {"code": "not_found", "message": "This investigation does not exist (anymore)."}
    )


async def _detail(svc: Svc, identifier: str) -> Detail:
    query = (
        select(Investigation)
        .where(Investigation.id == identifier)
        .options(
            selectinload(Investigation.tasks),
            selectinload(Investigation.evidence).selectinload(Evidence.entities),
            selectinload(Investigation.entities),
            selectinload(Investigation.relations),
        )
    )
    async with svc.db.read() as session:
        item = await session.scalar(query)
    if item is None:
        raise _not_found()
    entities = {e.id: EntityOut.model_validate(e) for e in item.entities}
    numbers = {e.id: evidence_id(e.number) for e in item.evidence}

    def relation(row: Relation) -> RelationOut:
        return RelationOut(
            source=entities[row.source_id],
            type=row.type,
            target=entities[row.target_id],
            evidence=numbers[row.evidence_id],
        )

    return Detail(
        **_columns(item),
        evidence_count=len(item.evidence),
        steps_total=len(item.tasks),
        steps_ended=sum(t.status in {"done", "failed", "skipped"} for t in item.tasks),
        steps_failed=sum(t.status == "failed" for t in item.tasks),
        tasks=[
            TaskOut(**_columns(t), title=STEPS[t.step].title, contacts=STEPS[t.step].contacts)
            for t in item.tasks
        ],
        evidence=[
            EvidenceOut(
                **{
                    **_columns(e),
                    "id": numbers[e.id],
                    "entities": [EntityOut.model_validate(x) for x in e.entities],
                }
            )
            for e in item.evidence
        ],
        relations=[relation(r) for r in item.relations],
    )


@router.post("/plan", summary="Show which steps an investigation would run")
async def plan(request: PlanRequest, svc: Svc) -> Plan:
    settings = await svc.settings.load()
    return make_plan(request.starting_points, request.scope, settings.research.max_depth, settings.sources)


@router.post("/investigations", status_code=201, summary="Create and start an investigation")
async def create(request: CreateRequest, svc: Svc) -> Detail:
    targets, problems = read_targets(request.starting_points)
    if problems or not targets:
        first = problems[0] if problems else None
        message = f"{first.text}: {first.message}" if first else "Enter at least one starting point."
        raise HTTPException(422, {"code": "invalid_starting_point", "message": message})
    name = request.name.strip() or ", ".join(t.value for t in targets)[:120]
    try:
        identifier = await svc.engine.create(
            name=name,
            objective=request.objective.strip(),
            targets=targets,
            scope=request.scope,
            skipped=request.skipped_steps,
            limits=request.limits or (await svc.settings.load()).research,
        )
    except NotPossible as exc:
        raise HTTPException(422, {"code": "nothing_to_do", "message": str(exc)}) from exc
    return await _detail(svc, identifier)


@router.get("/investigations", summary="All investigations, newest first")
async def listing(svc: Svc) -> list[Summary]:
    ended = Task.status.in_(("done", "failed", "skipped"))
    mine = Task.investigation_id == Investigation.id
    evidence = select(func.count(Evidence.id)).where(Evidence.investigation_id == Investigation.id)
    query = select(
        Investigation,
        evidence.scalar_subquery(),
        select(func.count(Task.id)).where(mine).scalar_subquery(),
        select(func.count(Task.id)).where(mine, ended).scalar_subquery(),
        select(func.count(Task.id)).where(mine, Task.status == "failed").scalar_subquery(),
    ).order_by(Investigation.created_at.desc())
    async with svc.db.read() as session:
        rows = (await session.execute(query)).all()
    return [
        Summary(
            **_columns(item),
            evidence_count=found,
            steps_total=total,
            steps_ended=done,
            steps_failed=failed,
        )
        for item, found, total, done, failed in rows
    ]


@router.get("/evidence/recent", summary="The latest evidence of all investigations")
async def recent_evidence(svc: Svc, limit: Annotated[int, Query(ge=1, le=50)] = 5) -> list[RecentEvidence]:
    query = (
        select(Evidence, Investigation.name)
        .join(Investigation, Investigation.id == Evidence.investigation_id)
        .order_by(Evidence.id.desc())
        .limit(limit)
    )
    async with svc.db.read() as session:
        rows = (await session.execute(query)).all()
    return [
        RecentEvidence(
            investigation_id=e.investigation_id,
            investigation_name=name,
            id=evidence_id(e.number),
            statement=e.statement,
            retrieved_at=e.retrieved_at,
        )
        for e, name in rows
    ]


@router.get("/investigations/{identifier}", summary="One investigation with everything found")
async def detail(identifier: str, svc: Svc) -> Detail:
    return await _detail(svc, identifier)


@router.post("/investigations/{identifier}/{action}", summary="Pause, resume, cancel or retry")
async def control(identifier: str, action: Literal["pause", "resume", "cancel", "retry"], svc: Svc) -> Detail:
    actions: dict[str, Callable[[str], Awaitable[None]]] = {
        "pause": svc.engine.pause,
        "resume": svc.engine.resume,
        "cancel": svc.engine.cancel,
        "retry": svc.engine.retry,
    }
    try:
        await actions[action](identifier)
    except KeyError as exc:
        raise _not_found() from exc
    except NotPossible as exc:
        raise HTTPException(409, {"code": "not_possible", "message": str(exc)}) from exc
    return await _detail(svc, identifier)


@router.delete("/investigations/{identifier}", status_code=204, summary="Delete permanently")
async def delete(identifier: str, svc: Svc) -> None:
    try:
        await svc.engine.delete(identifier)
    except KeyError as exc:
        raise _not_found() from exc
    await svc.audit.record("investigation.deleted", id=identifier)


@router.get("/investigations/{identifier}/events", summary="Announces changes (server-sent events)")
async def events(identifier: str, svc: Svc) -> StreamingResponse:
    await _detail(svc, identifier)

    async def stream() -> AsyncIterator[str]:
        async for changed in svc.engine.changes(identifier):
            yield "data: changed\n\n" if changed else ": still connected\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.get("/investigations/{identifier}/export", summary="Download as JSON")
async def export(identifier: str, svc: Svc) -> JSONResponse:
    data = await _detail(svc, identifier)
    await svc.audit.record("investigation.exported", id=identifier)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", data.name).strip("-.")[:60] or "investigation"
    return JSONResponse(
        {
            "format": "katzenauge-investigation",
            "format_version": 1,
            "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "katzenauge_version": __version__,
            "investigation": data.model_dump(mode="json"),
        },
        headers={"Content-Disposition": f'attachment; filename="katzenauge-{name}.json"'},
    )
