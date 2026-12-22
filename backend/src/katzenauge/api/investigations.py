"""HTTP endpoints for investigations."""

import asyncio
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from .. import __version__
from ..ai.base import AIError
from ..models import Evidence, Investigation, Relation, StoredFile, Task
from ..modules.base import Step
from ..modules.registry import STEPS
from ..report.build import build_report
from ..report.pdf import PdfUnavailable, create_pdf
from ..research.analyst import Advice, Analyst
from ..research.engine import NotPossible
from ..research.internal import INTERNAL, InternalStep
from ..research.plan import Plan, Scope, make_plan
from ..research.schemas import (
    ConclusionOut,
    Detail,
    EntityOut,
    EvidenceOut,
    LinkOut,
    RelationOut,
    Summary,
    TaskOut,
    UTCTime,
)
from ..settings_store import ResearchSettings
from .dependencies import Svc

router = APIRouter(prefix="/api/v1", tags=["investigations"])

StartingPoints = Annotated[list[Annotated[str, Field(max_length=2000)]], Field(max_length=20)]


class PlanRequest(BaseModel):
    starting_points: StartingPoints = []
    #: Ids of uploaded files.
    files: list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]] = Field(default=[], max_length=20)
    scope: Scope = "full"

    @model_validator(mode="after")
    def _something(self) -> "PlanRequest":
        if not any(p.strip() for p in self.starting_points) and not self.files:
            raise ValueError("Enter a starting point or add a file.")
        return self


class AdviceRequest(PlanRequest):
    objective: str = Field(min_length=3, max_length=2000)


class CreateRequest(PlanRequest):
    #: Required when usernames are looked up.
    purpose: Literal["own", "authorized", "organization"] | None = None
    name: str = Field(default="", max_length=120)
    objective: str = Field(default="", max_length=2000)
    skipped_steps: list[str] = Field(default=[], max_length=50)
    limits: ResearchSettings | None = None


class RecentEvidence(BaseModel):
    investigation_id: str
    investigation_name: str
    id: str
    statement: str
    retrieved_at: UTCTime


def evidence_id(number: int) -> str:
    return f"E-{number:03}"


def shown(kind: str, value: str) -> str:
    """How a target is written for people."""
    return f"@{value}" if kind == "username" else f"“{value}”" if kind == "search" else value


def _step(name: str) -> Step | InternalStep:
    return INTERNAL[name] if name in INTERNAL else STEPS[name]


def _columns(row: Any) -> dict[str, Any]:
    return {c.key: getattr(row, c.key) for c in row.__table__.columns}


def _not_found() -> HTTPException:
    return HTTPException(
        404, {"code": "not_found", "message": "This investigation does not exist (anymore)."}
    )


async def load_detail(svc: Svc, identifier: str) -> Detail:
    query = (
        select(Investigation)
        .where(Investigation.id == identifier)
        .options(
            selectinload(Investigation.tasks),
            selectinload(Investigation.evidence).selectinload(Evidence.entities),
            selectinload(Investigation.entities),
            selectinload(Investigation.relations),
            selectinload(Investigation.links),
            selectinload(Investigation.conclusions),
            selectinload(Investigation.files),
        )
    )
    async with svc.db.read() as session:
        item = await session.scalar(query)
    if item is None:
        raise _not_found()
    entities = {e.id: EntityOut.model_validate(e) for e in item.entities}
    numbers = {e.id: evidence_id(e.number) for e in item.evidence}
    labels = {f.id: f.name for f in item.files}
    labels |= {
        t.target: shown(t.target_type, t.target)
        for t in item.tasks
        if t.target_type in ("username", "search")
    }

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
            TaskOut(
                label=labels.get(t.target, t.target),
                **_columns(t),
                title=_step(t.step).title,
                contacts=_step(t.step).contacts,
            )
            # Lookups first, then the closing steps, which is also the order they run in.
            for t in sorted(item.tasks, key=lambda t: INTERNAL[t.step].rank if t.step in INTERNAL else 0)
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
        files=[svc.files.describe(f) for f in item.files],
        links=[
            LinkOut(
                kind=x.kind,
                title=x.title,
                explanation=x.explanation,
                evidence=[numbers[x.first_id], numbers[x.second_id]],
            )
            for x in item.links
        ],
        conclusions=[
            ConclusionOut(
                kind=c.kind,
                origin=c.origin,
                statement=c.statement,
                detail=c.detail,
                evidence=[evidence_id(n) for n in c.evidence_numbers],
                confidence=c.confidence,
            )
            for c in item.conclusions
        ],
    )


async def _files(svc: Svc, identifiers: list[str]) -> list[StoredFile]:
    rows = []
    for identifier in dict.fromkeys(identifiers):
        row = await svc.files.get(identifier)
        if row is None:
            raise HTTPException(422, {"code": "file_missing", "message": "A file was removed. Add it again."})
        rows.append(row)
    return rows


async def _plan(svc: Svc, request: PlanRequest) -> tuple[Plan, list[StoredFile]]:
    settings = await svc.settings.load()
    files = await _files(svc, request.files)
    abilities = await svc.engine.abilities()
    plan = make_plan(
        request.starting_points,
        request.scope,
        settings.research.max_depth,
        settings.sources,
        files,
        abilities,
    )
    return plan, files


@router.post("/plan", summary="Show which steps an investigation would run")
async def plan(request: PlanRequest, svc: Svc) -> Plan:
    return (await _plan(svc, request))[0]


@router.post("/plan/advice", summary="Ask the local AI which steps help with the objective")
async def advice(request: AdviceRequest, svc: Svc) -> Advice:
    settings = await svc.settings.load()
    result, _ = await _plan(svc, request)
    if result.problems or not result.targets:
        raise HTTPException(
            422, {"code": "invalid_starting_point", "message": "Correct the starting points first."}
        )
    steps = {s.step: s.title for group in result.groups for s in group.steps if s.ready}
    try:
        return await Analyst(svc.ai).advise(settings.ai, request.objective, result.targets, steps)
    except AIError as exc:
        raise HTTPException(503, {"code": exc.code, "message": exc.message}) from exc


@router.post("/investigations", status_code=201, summary="Create and start an investigation")
async def create(request: CreateRequest, svc: Svc) -> Detail:
    result, files = await _plan(svc, request)
    targets, problems = result.targets, result.problems
    if problems or not targets:
        first = problems[0] if problems else None
        message = f"{first.text}: {first.message}" if first else "Enter at least one starting point."
        raise HTTPException(422, {"code": "invalid_starting_point", "message": message})
    if any(t.type == "username" for t in targets) and request.purpose is None:
        raise HTTPException(
            422,
            {
                "code": "purpose_required",
                "message": "Say why you look up these usernames. Katzenauge is for your own accounts, authorized work "
                "and accounts of organizations.",
            },
        )
    labels = {f.id: f.name for f in files}
    name = (
        request.name.strip() or ", ".join(labels.get(t.value, shown(t.type, t.value)) for t in targets)[:120]
    )
    try:
        identifier = await svc.engine.create(
            name=name,
            objective=request.objective.strip(),
            targets=targets,
            scope=request.scope,
            skipped=request.skipped_steps,
            purpose=request.purpose if any(t.type == "username" for t in targets) else None,
            limits=request.limits or (await svc.settings.load()).research,
        )
    except NotPossible as exc:
        raise HTTPException(422, {"code": "nothing_to_do", "message": str(exc)}) from exc
    return await load_detail(svc, identifier)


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
    return await load_detail(svc, identifier)


@router.post("/investigations/{identifier}/{action}", summary="Pause, resume, cancel, retry or analyse")
async def control(
    identifier: str, action: Literal["pause", "resume", "cancel", "retry", "analyse"], svc: Svc
) -> Detail:
    actions: dict[str, Callable[[str], Awaitable[None]]] = {
        "pause": svc.engine.pause,
        "resume": svc.engine.resume,
        "cancel": svc.engine.cancel,
        "retry": svc.engine.retry,
        "analyse": svc.engine.analyse,
    }
    try:
        await actions[action](identifier)
    except KeyError as exc:
        raise _not_found() from exc
    except NotPossible as exc:
        raise HTTPException(409, {"code": "not_possible", "message": str(exc)}) from exc
    return await load_detail(svc, identifier)


@router.delete("/investigations/{identifier}", status_code=204, summary="Delete permanently")
async def delete(identifier: str, svc: Svc) -> None:
    try:
        await svc.engine.delete(identifier)
    except KeyError as exc:
        raise _not_found() from exc
    await svc.audit.record("investigation.deleted", id=identifier)


@router.get("/investigations/{identifier}/events", summary="Announces changes (server-sent events)")
async def events(identifier: str, svc: Svc) -> StreamingResponse:
    await load_detail(svc, identifier)

    async def stream() -> AsyncIterator[str]:
        async for changed in svc.engine.changes(identifier):
            yield "data: changed\n\n" if changed else ": still connected\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.get(
    "/investigations/{identifier}/report.pdf",
    summary="The report as PDF",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def report(identifier: str, svc: Svc) -> Response:
    data = await load_detail(svc, identifier)
    if data.status in {"running", "pausing"}:
        raise HTTPException(
            409, {"code": "not_possible", "message": "Wait until the investigation has ended."}
        )
    options = (await svc.settings.load()).export
    try:
        content = await asyncio.to_thread(create_pdf, build_report(data), options)
    except PdfUnavailable as exc:
        raise HTTPException(503, {"code": "pdf_unavailable", "message": str(exc)}) from exc
    await svc.audit.record("investigation.reported", id=identifier)
    disposition = f'inline; filename="{_file_name(data.name)}.pdf"'
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": disposition})


def _file_name(name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")[:60]
    return f"katzenauge-{safe or 'investigation'}"


@router.get("/investigations/{identifier}/export", summary="Download as JSON")
async def export(identifier: str, svc: Svc) -> JSONResponse:
    data = await load_detail(svc, identifier)
    await svc.audit.record("investigation.exported", id=identifier)
    return JSONResponse(
        {
            "format": "katzenauge-investigation",
            "format_version": 2,
            "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "katzenauge_version": __version__,
            "investigation": data.model_dump(mode="json"),
        },
        headers={"Content-Disposition": f'attachment; filename="{_file_name(data.name)}.json"'},
    )
