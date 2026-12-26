from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from backend.api.deps import DbSession
from backend.schemas.api import DashboardSummary, FiltersOut, PhoneAccessOut
from backend.services import dashboard, phone, reference

public_router = APIRouter(tags=["public"])
router = APIRouter(prefix="/meta", tags=["reference"])


@public_router.get("/health", summary="Liveness; does not touch the database")
def health() -> dict[str, str]:
    return {"status": "ok"}


@public_router.get("/public/overview", summary="Headline numbers for the landing page")
def overview(db: DbSession) -> DashboardSummary:
    return dashboard.summary(db)


# Public, because the phone that asks has no session yet.
@public_router.get("/public/phone", summary="Address for phones, and the Android app if there is one")
def phone_access() -> PhoneAccessOut:
    return phone.access()


@public_router.get("/public/phone/android", response_class=FileResponse, summary="The Android app (APK)")
def android_app() -> FileResponse:
    return FileResponse(phone.require_android_file(), media_type="application/vnd.android.package-archive",
                        filename="sentinel-ai.apk", headers={"Cache-Control": "no-cache"})


@router.get("/filters", summary="Competitions, seasons and the metric catalogue")
def filters(db: DbSession) -> FiltersOut:
    return reference.filters(db)
