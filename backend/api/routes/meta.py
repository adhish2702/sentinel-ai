from __future__ import annotations

from fastapi import APIRouter

from backend.api.deps import DbSession
from backend.schemas.api import DashboardSummary, FiltersOut
from backend.services import dashboard, reference

public_router = APIRouter(tags=["public"])
router = APIRouter(prefix="/meta", tags=["reference"])


@public_router.get("/health", summary="Liveness; does not touch the database")
def health() -> dict[str, str]:
    return {"status": "ok"}


@public_router.get("/public/overview", summary="Headline numbers for the landing page")
def overview(db: DbSession) -> DashboardSummary:
    return dashboard.summary(db)


@router.get("/filters", summary="Competitions, seasons and the metric catalogue")
def filters(db: DbSession) -> FiltersOut:
    return reference.filters(db)
