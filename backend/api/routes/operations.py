"""Models, monitoring, datasets, jobs, users and system status."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool

from backend.api.deps import AdminUser, CurrentUser, DbSession
from backend.api.routes.videos import FILE_BODY
from backend.schemas.api import (
    DatasetOut,
    ExperimentRun,
    JobLogOut,
    JobOut,
    ModelVersionOut,
    MonitoringOut,
    SystemStatus,
    TrainIn,
    UserAdminUpdate,
    UserOut,
)
from backend.services import auth, datasets, insights, jobs, models, system
from backend.services.storage import single_file

router = APIRouter()


# -------------------------------------------------------------------------------- models ---
@router.get("/models", tags=["models"])
def list_models(db: DbSession) -> list[ModelVersionOut]:
    return models.list_models(db)


@router.post("/models/train", tags=["models"], status_code=202, summary="Queue a training pipeline (admin)")
def train(db: DbSession, user: AdminUser, data: TrainIn) -> JobOut:
    return models.start_training(db, user, data)


@router.post("/models/{model_id}/activate", tags=["models"], summary="Serve another version (admin)")
def activate(db: DbSession, user: AdminUser, model_id: int) -> ModelVersionOut:
    return models.activate(db, user, model_id)


@router.get("/experiments", tags=["models"], summary="Recent MLflow runs")
def experiments() -> list[ExperimentRun]:
    return models.experiments()


# ---------------------------------------------------------------------------- monitoring ---
@router.get("/monitoring", tags=["monitoring"])
def monitoring(db: DbSession) -> MonitoringOut:
    return insights.monitoring(db)


@router.post("/monitoring/drift", tags=["monitoring"], status_code=202, summary="Queue a drift report (admin)")
def drift(db: DbSession, user: AdminUser) -> JobOut:
    return models.start_drift_report(db, user)


# ------------------------------------------------------------------------------ datasets ---
@router.get("/datasets", tags=["datasets"])
def list_datasets(db: DbSession) -> list[DatasetOut]:
    return datasets.list_datasets(db)


@router.post("/datasets", tags=["datasets"], status_code=201, openapi_extra=FILE_BODY,
             summary="Upload and validate a CSV file (admin)")
async def upload_dataset(request: Request, db: DbSession, user: AdminUser) -> DatasetOut:
    file = await single_file(request)
    try:
        row = await run_in_threadpool(datasets.upload, db, user, file.file, file.filename)
    finally:
        await file.close()
    return DatasetOut.model_validate(row)


@router.get("/datasets/{dataset_id}", tags=["datasets"])
def get_dataset(db: DbSession, dataset_id: int) -> DatasetOut:
    return datasets.get_dataset(db, dataset_id)


@router.post("/datasets/{dataset_id}/ingest", tags=["datasets"], status_code=202,
             summary="Queue the import of a validated results file (admin)")
def ingest_dataset(db: DbSession, user: AdminUser, dataset_id: int) -> JobOut:
    return datasets.start_ingestion(db, user, dataset_id)


@router.delete("/datasets/{dataset_id}", tags=["datasets"], status_code=204,
               summary="Delete an uploaded file (admin); imported matches stay")
def delete_dataset(db: DbSession, _: AdminUser, dataset_id: int) -> None:
    datasets.delete_dataset(db, dataset_id)


# ------------------------------------------------------------------------ jobs and system ---
@router.get("/jobs", tags=["jobs"], summary="Your jobs; administrators see everyone's")
def list_jobs(
    db: DbSession, user: CurrentUser, kind: Literal["video", "training", "ingestion", "drift"] | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[JobOut]:
    return jobs.list_jobs(db, user, kind=kind, everyone=user.role == "admin", limit=limit)


@router.get("/jobs/{job_id}", tags=["jobs"])
def get_job(db: DbSession, user: CurrentUser, job_id: UUID) -> JobOut:
    return jobs.get_job(db, user, job_id)


@router.get("/jobs/{job_id}/logs", tags=["jobs"])
def job_logs(db: DbSession, user: CurrentUser, job_id: UUID) -> list[JobLogOut]:
    return jobs.job_logs(db, user, job_id)


@router.get("/system/status", tags=["system"])
def system_status(db: DbSession) -> SystemStatus:
    return system.system_status(db)


# --------------------------------------------------------------------------------- users ---
@router.get("/users", tags=["users"], summary="All accounts (admin)")
def list_users(db: DbSession, _: AdminUser) -> list[UserOut]:
    return auth.list_users(db)


@router.patch("/users/{user_id}", tags=["users"], summary="Change a role or disable an account (admin)")
def update_user(db: DbSession, admin: AdminUser, user_id: int, data: UserAdminUpdate) -> UserOut:
    return auth.admin_update_user(db, admin, user_id, data)
