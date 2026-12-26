"""Application factory. Run with: python -m uvicorn backend.main:app --port 8000"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
import anyio.to_thread
from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from backend.api.deps import current_user
from backend.api.routes import (
    analyst,
    auth,
    dashboard,
    football,
    insights,
    meta,
    operations,
    players,
    predictions,
    videos,
)
from backend.core.config import (
    API_PREFIX,
    APP_VERSION,
    PHONE_APP_ORIGIN,
    get_backend_settings,
    validate_startup_settings,
)
from backend.core.embedded import start_worker, stop_worker
from backend.core.engines import warm_up
from backend.core.errors import register_handlers
from backend.core.logging import configure_logging
from backend.core.middleware import BodyLimitMiddleware, RequestContextMiddleware
from backend.services.auth import ensure_admin
from shared.config import get_settings
from shared.db import session_scope

log = logging.getLogger("sentinel.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings, backend = get_settings(), get_backend_settings()
    settings.ensure_dirs()
    anyio.to_thread.current_default_thread_limiter().total_tokens = backend.request_threads
    app.state.db_slots = anyio.Semaphore(backend.request_threads)
    with session_scope() as session:
        ensure_admin(session)
    log.info("api started", extra={"environment": settings.environment, "version": APP_VERSION})
    if backend.warm_engines:
        warm_up()
    worker = start_worker() if backend.embedded_worker else None
    try:
        yield
    finally:
        if worker is not None:
            stop_worker(worker)
        log.info("api stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    validate_startup_settings()
    production = settings.environment == "production"
    app = FastAPI(
        title="SENTINEL AI", version=APP_VERSION, lifespan=lifespan,
        docs_url=None if production else "/docs", redoc_url=None,
        openapi_url=None if production else "/openapi.json",
    )
    register_handlers(app)

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(meta.public_router)
    api.include_router(videos.media_router)  # protected by the signature in the link
    api.include_router(auth.router)  # register and login are public, the rest declares its user
    for module in (meta, dashboard, football, players, predictions, insights, analyst, videos, operations):
        api.include_router(module.router, dependencies=[Depends(current_user)])
    app.include_router(api)

    # The last one added is the outermost. CORS stays outside the error boundary, so that the
    # browser can read 413 and 500 answers too.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=2048)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware, allow_origins=[*settings.cors_origins, PHONE_APP_ORIGIN], allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "Range"],
        expose_headers=["X-Request-ID", "Retry-After", "Content-Range", "Accept-Ranges"], max_age=600,
    )
    return app


app = create_app()
