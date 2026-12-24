"""Service-level errors and their translation to ``{"detail": ...}`` responses."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from shared.registry import ModelNotTrained

log = logging.getLogger("sentinel.api")


class ApiError(Exception):
    """Raised by services; carries the HTTP status and a message that is safe to show."""

    status = 400

    def __init__(self, detail: str, *, headers: dict[str, str] | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.headers = headers


class Unauthorized(ApiError):
    status = 401

    def __init__(self, detail: str = "Not authenticated") -> None:
        super().__init__(detail, headers={"WWW-Authenticate": "Bearer"})


class Forbidden(ApiError):
    status = 403


class NotFound(ApiError):
    status = 404


class Conflict(ApiError):
    status = 409


class TooLarge(ApiError):
    status = 413


class UnsupportedType(ApiError):
    status = 415


class Invalid(ApiError):
    status = 422


class RateLimited(ApiError):
    status = 429

    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many attempts. Try again later.", headers={"Retry-After": str(max(1, retry_after))})


class Unavailable(ApiError):
    status = 503


def register_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, exc.status, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        # the default answer repeats the rejected value: it can be a password, and NaN is not valid JSON
        detail = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse({"detail": detail}, 422)

    @app.exception_handler(ModelNotTrained)
    async def _not_trained(_: Request, exc: ModelNotTrained) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, 503)

    @app.exception_handler(DataError)
    async def _data_error(request: Request, exc: DataError) -> JSONResponse:
        # e.g. NUL characters or numbers outside the column range: a client problem, not a crash
        log.warning("rejected value", extra={"route": request.url.path, "error": type(exc.orig).__name__})
        return JSONResponse({"detail": "The request contains a value that cannot be stored or compared"}, 422)

    @app.exception_handler(OperationalError)
    @app.exception_handler(PoolTimeout)
    async def _database_down(_: Request, exc: Exception) -> JSONResponse:
        log.error("database unavailable", exc_info=exc)
        return JSONResponse({"detail": "The database is unavailable. Try again shortly."}, 503)
