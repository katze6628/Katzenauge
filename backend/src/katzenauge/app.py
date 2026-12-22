"""Builds the web application."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, logs
from .api import files, investigations, routes
from .config import Config
from .db import migrate
from .logs import LOGGER
from .security import guard
from .services import Services

WEB = Path(__file__).parent / "web"


def create_app(
    config: Config | None = None, build: Callable[[Config], Services] = Services.create
) -> FastAPI:
    config = config or Config()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config.prepare_directories()
        logs.configure(config.log_path)
        await asyncio.to_thread(migrate, config.database_path)
        services = build(config)
        await services.engine.recover()
        await services.files.prune()
        settings = await services.settings.load()
        LOGGER.setLevel(settings.logging.level)
        await services.audit.prune(settings.privacy.activity_retention_days)
        await services.audit.record("app.started", version=__version__)
        LOGGER.info("app.started", extra={"data": {"version": __version__}})
        app.state.services = services
        yield
        LOGGER.info("app.stopped")
        await services.close()

    # The interactive docs load scripts from a CDN, so only the machine-readable schema is served.
    app = FastAPI(
        title="Katzenauge API",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.middleware("http")(guard)

    def error(status: int, body: dict[str, Any]) -> JSONResponse:
        return JSONResponse({"error": body}, status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail: Any = exc.detail
        body = detail if isinstance(detail, dict) else {"code": "http", "message": str(detail)}
        return error(exc.status_code, body)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        return error(422, {"code": "invalid_request", "message": str(exc.errors()[0]["msg"])})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        LOGGER.error("request.failed", exc_info=exc, extra={"data": {"path": request.url.path}})
        return error(
            500,
            {
                "code": "internal",
                "message": "Something went wrong inside Katzenauge. The log file has the details.",
            },
        )

    app.include_router(routes.router)
    app.include_router(investigations.router)
    app.include_router(files.router)
    if (WEB / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def page(path: str) -> FileResponse:
            if path.startswith(("api/", "assets/")):
                raise HTTPException(404, "Not found")
            if path == "favicon.svg":
                return FileResponse(WEB / "favicon.svg")
            return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    return app
