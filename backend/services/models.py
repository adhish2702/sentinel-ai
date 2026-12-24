"""Model registry and experiment tracking."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core import cache
from backend.core.engines import engine
from backend.core.errors import Conflict, NotFound
from backend.schemas.api import ExperimentRun, TrainIn
from backend.services import jobs
from shared import registry
from shared.db.models import Job, ModelVersion, User

log = logging.getLogger("sentinel.models")
PIPELINE_LABELS = {
    "match_outcome": "match outcome models", "xg": "expected goals model", "players": "player profiles",
    "anomaly": "anomaly detection", "deep": "deep learning models", "all": "all models",
}


def list_models(db: Session) -> list[ModelVersion]:
    return list(db.scalars(
        select(ModelVersion).order_by(ModelVersion.name, ModelVersion.trained_at.desc(), ModelVersion.id.desc())
        .limit(500)))


def activate(db: Session, user: User, model_id: int) -> ModelVersion:
    row = db.get(ModelVersion, model_id)
    if row is None:
        raise NotFound("Model version not found")
    if not registry.artifact_path(row).exists():
        raise Conflict("The files of this version are no longer on the server, so it cannot be activated")
    user_id = user.id
    db.commit()
    registry.activate(model_id)
    cache.clear()
    cache.refresh_engine_state()
    log.info("model activated", extra={"model": row.name, "version": row.version, "by": user_id})
    db.refresh(row)
    return row


def start_training(db: Session, user: User, data: TrainIn) -> Job:
    return jobs.create_job(
        db, kind="training", title=f"Train {PIPELINE_LABELS[data.pipeline]}", payload={"pipeline": data.pipeline},
        user_id=user.id, exclusive="training")


def start_drift_report(db: Session, user: User) -> Job:
    return jobs.create_job(db, kind="drift", title="Data drift report", payload={}, user_id=user.id, exclusive="drift")


def experiments() -> list[ExperimentRun]:
    return cache.cached(
        "experiments", lambda: [ExperimentRun(**run) for run in engine("mlops.experiments", "list_runs")()], ttl=30)
