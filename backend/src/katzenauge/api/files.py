"""Uploading files and showing pictures made from them."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from ..files.store import FileOut, TooLarge, Unsupported, identify
from .dependencies import Svc

router = APIRouter(prefix="/api/v1/files", tags=["files"])
BODY = {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}


@router.post(
    "", status_code=201, summary="Upload one file as the request body", openapi_extra={"requestBody": BODY}
)
async def upload(request: Request, svc: Svc, name: Annotated[str, Query(max_length=500)]) -> FileOut:
    try:
        row = await svc.files.save(request.stream(), name)
    except TooLarge as exc:
        raise HTTPException(413, {"code": "too_large", "message": str(exc)}) from exc
    except Unsupported as exc:
        raise HTTPException(415, {"code": "unsupported", "message": str(exc)}) from exc
    await svc.audit.record("file.uploaded", id=row.id, kind=row.kind, size=row.size)
    return svc.files.describe(row)


@router.get("/{identifier}/view/{view}", summary="A picture of an image file", response_class=FileResponse)
async def view(identifier: str, view: Literal["original", "preview", "ela"], svc: Svc) -> FileResponse:
    row = await svc.files.get(identifier)
    if row is None or row.kind != "image":
        raise HTTPException(404, {"code": "not_found", "message": "This image does not exist (anymore)."})
    if view == "original":
        path, media = svc.files.path(row.sha256), identify(svc.files.path(row.sha256))[2]
    else:
        path, media = svc.files.derived(row.sha256) / f"{view}.png", "image/png"
    if media is None or not path.exists():
        raise HTTPException(404, {"code": "not_found", "message": "This picture is not available."})
    return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=3600"})
