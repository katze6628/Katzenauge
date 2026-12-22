"""Protects the local server from other websites open in the same browser."""

from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .files.store import MAX_BYTES as MAX_UPLOAD_BYTES

LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}
MAX_BODY_BYTES = 64 * 1024
UPLOAD_PATH = "/api/v1/files"
CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


def _refuse(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status)


async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    # A foreign Host header means a website pointed its own name here (DNS rebinding).
    try:
        name = urlsplit(f"//{request.headers.get('host', '')}").hostname
    except ValueError:
        name = None
    if name not in LOCAL_NAMES:
        return _refuse(400, "bad_host", "Open Katzenauge at its local address.")
    if request.method not in {"GET", "HEAD"}:
        origin = request.headers.get("origin")
        if origin is not None and origin != f"http://{request.headers['host']}":
            return _refuse(403, "bad_origin", "This request came from another website.")
        # Browsers cannot send this header across sites without permission.
        if request.headers.get("x-katzenauge") != "1":
            return _refuse(403, "missing_header", "Send the header X-Katzenauge: 1.")
        length = request.headers.get("content-length", "0")
        if "transfer-encoding" in request.headers or not length.isdigit():
            return _refuse(411, "length_required", "Send a Content-Length header.")
        limit = MAX_UPLOAD_BYTES if request.url.path == UPLOAD_PATH else MAX_BODY_BYTES
        if int(length) > limit:
            return _refuse(413, "too_large", "The request is too large.")
    response = await call_next(request)
    # Browsers show PDF files in a viewer of their own, which this policy could stop.
    if response.headers.get("content-type") != "application/pdf":
        response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response
