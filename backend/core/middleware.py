"""Pure ASGI middleware: request ids, access log, security headers, body limits, last-resort errors."""

from __future__ import annotations

import json
import logging
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.core.config import API_PREFIX, get_backend_settings
from backend.core.logging import request_id
from shared.config import get_settings

log = logging.getLogger("sentinel.http")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'"
MULTIPART_SLACK = 64 * 1024  # boundaries and part headers around the file


def _json_response(status: int, payload: dict) -> tuple[Message, Message]:
    body = json.dumps(payload).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    return (
        {"type": "http.response.start", "status": status, "headers": headers},
        {"type": "http.response.body", "body": body},
    )


def _route_label(scope: Scope) -> str:
    """Path for the log. Media paths carry a signed token, so only their template is logged."""
    path = scope["path"]
    return f"{API_PREFIX}/media/{{token}}" if path.startswith(f"{API_PREFIX}/media/") else path


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = uuid.uuid4().hex[:16]
        token = request_id.set(rid)
        started, status, response_started = time.perf_counter(), 500, False
        is_api = scope["path"].startswith(API_PREFIX)

        async def send_wrapper(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status, response_started = message["status"], True
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = rid
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if is_api:
                    headers.setdefault("Content-Security-Policy", API_CSP)
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            log.exception("unhandled error", extra={"method": scope["method"], "path": _route_label(scope)})
            if response_started:
                raise  # too late for a clean answer; let the server drop the connection
            for message in _json_response(500, {"detail": "Internal server error", "request_id": rid}):
                await send_wrapper(message)
        finally:
            log.info("request", extra={
                "method": scope["method"], "path": _route_label(scope), "status": status,
                "duration_ms": round(1000 * (time.perf_counter() - started), 1),
            })
            request_id.reset(token)


class BodyLimitMiddleware:
    """Stops reading as soon as a body passes its limit, whatever Content-Length claims."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @staticmethod
    def limit_for(method: str, path: str) -> int:
        settings = get_settings()
        if method == "POST" and path.rstrip("/") == f"{API_PREFIX}/videos":
            return settings.max_video_upload_mb * 1024 * 1024 + MULTIPART_SLACK
        if method == "POST" and path.rstrip("/") == f"{API_PREFIX}/datasets":
            return settings.max_dataset_upload_mb * 1024 * 1024 + MULTIPART_SLACK
        return get_backend_settings().max_body_kb * 1024

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope["method"], scope["path"])
        detail = f"The request body is larger than the limit of {limit // 1024} KB"
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            for message in _json_response(413, {"detail": detail}):
                await send(message)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # HTTPException passes through FastAPI's body parsing and becomes a clean 413
                    raise HTTPException(413, detail)
            return message

        await self.app(scope, limited_receive, send)
