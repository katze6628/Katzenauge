"""HTTP endpoints under /api/v1."""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ValidationError

from .. import __version__
from ..ai.base import AIError
from ..ai.service import AIStatus, AITestResult
from ..catalog import MODULES, ModuleInfo
from ..diagnostics import Check, run_checks
from ..logs import LOGGER
from ..services import Services
from ..settings_store import AISettings, AppSettings, LoggingSettings, PrivacySettings

router = APIRouter(prefix="/api/v1")


def services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


Svc = Annotated[Services, Depends(services)]


class Health(BaseModel):
    status: Literal["ok"]
    version: str


class Storage(BaseModel):
    data_dir: str
    database_bytes: int
    log_file: str


class ActivityEntry(BaseModel):
    id: int
    at: datetime
    action: str
    detail: dict[str, Any]


@router.get("/health", summary="Is the server running?")
async def health() -> Health:
    return Health(status="ok", version=__version__)


@router.get("/modules", summary="Research modules and their availability")
async def modules() -> list[ModuleInfo]:
    return MODULES


@router.get("/settings", summary="All settings")
async def get_settings(svc: Svc) -> AppSettings:
    return await svc.settings.load()


@router.patch("/settings/{section}", summary="Change part of one settings section")
async def patch_settings(
    section: Literal["appearance", "ai", "research", "privacy", "logging"],
    changes: dict[str, Any],
    svc: Svc,
) -> AppSettings:
    try:
        value = await svc.settings.merged(section, changes)
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(map(str, first["loc"]))
        message = first["msg"].removeprefix("Value error, ")
        raise HTTPException(
            422, {"code": "invalid_setting", "field": field, "message": message}
        ) from exc
    if isinstance(value, AISettings):
        try:
            svc.ai.check_address(value.base_url)
            if value.model:
                await svc.ai.check_model(value, value.model)
        except AIError as exc:
            raise HTTPException(422, {"code": exc.code, "message": exc.message}) from exc
    await svc.settings.save(section, value)
    if isinstance(value, LoggingSettings):
        LOGGER.setLevel(value.level)
    if isinstance(value, PrivacySettings):
        await svc.audit.prune(value.activity_retention_days)
    await svc.audit.record("settings.changed", section=section, fields=sorted(changes))
    return await svc.settings.load()


@router.get("/ai/status", summary="State of the local AI and its models")
async def ai_status(svc: Svc) -> AIStatus:
    return await svc.ai.status((await svc.settings.load()).ai)


@router.post("/ai/test", summary="Run one real request on the chosen model")
async def ai_test(svc: Svc) -> AITestResult:
    settings = (await svc.settings.load()).ai
    result = await svc.ai.test(settings)
    await svc.audit.record("ai.tested", model=settings.model, ok=result.ok)
    return result


@router.get("/diagnostics", summary="Checks of this computer")
async def diagnostics(svc: Svc) -> list[Check]:
    status = await svc.ai.status((await svc.settings.load()).ai)
    return await run_checks(svc.config, svc.db, status)


@router.get("/storage", summary="Where data is kept")
async def storage(svc: Svc) -> Storage:
    return Storage(
        data_dir=str(svc.config.data_dir),
        database_bytes=svc.config.database_path.stat().st_size,
        log_file=str(svc.config.log_path),
    )


@router.get("/activity", summary="Recent entries of the activity record")
async def activity(
    svc: Svc, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[ActivityEntry]:
    return [
        ActivityEntry(id=r.id, at=r.at.replace(tzinfo=UTC), action=r.action, detail=r.detail)
        for r in await svc.audit.recent(limit)
    ]
