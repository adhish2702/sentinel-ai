"""The job queue: creation, access control, and the state changes shared by the API and the worker.

Every transition is a conditional UPDATE on the current status, so the API and any number of
workers can act on the same job without overwriting each other.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import func, literal_column, select, text, update
from sqlalchemy.orm import Session

from backend.core.errors import Conflict, NotFound
from backend.schemas.api import JobLogOut, JobOut
from shared.db.models import Job, JobLog, User

ACTIVE = ("queued", "running")
KINDS = ("video", "training", "ingestion", "drift")
# Per-frame payloads of a video result, up to megabytes. Lists leave them out, the detail has them.
HEAVY_RESULT_KEYS = "array['tracks', 'ball_path', 'team_heatmaps', 'detections_timeline']"


def create_job(
    db: Session, *, kind: str, title: str, payload: dict[str, Any], user_id: int | None,
    job_id: uuid.UUID | None = None, exclusive: str | None = None,
) -> Job:
    """Queue a job. ``exclusive`` names work that must not be queued twice at the same time."""
    if exclusive is not None:
        # serialises the check below with other requests; released at commit
        db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"job:{exclusive}"})
        busy = db.scalar(select(Job.id).where(
            Job.status.in_(ACTIVE), Job.payload["exclusive"].astext == exclusive).limit(1))
        if busy:
            db.rollback()
            raise Conflict("This work is already queued or running")
        payload = {**payload, "exclusive": exclusive}
    job = Job(id=job_id or uuid.uuid4(), kind=kind, title=title[:200], status="queued", progress=0.0,
              stage="Waiting for a worker", payload=payload, user_id=user_id)
    db.add(job)
    db.flush()
    db.add(JobLog(job_id=job.id, level="INFO", message="Job queued"))
    db.commit()
    db.refresh(job)
    return job


def get_job(db: Session, user: User, job_id: uuid.UUID, *, kind: str | None = None, admin_access: bool = True) -> Job:
    """The job when ``user`` may see it. Someone else's job looks exactly like a missing one."""
    job = db.get(Job, job_id)
    allowed = job is not None and (job.user_id == user.id or (admin_access and user.role == "admin"))
    if not allowed or (kind is not None and job.kind != kind):
        raise NotFound("Job not found" if kind != "video" else "Video not found")
    return job


def list_jobs(
    db: Session, user: User, *, kind: str | None = None, everyone: bool = False, limit: int = 100
) -> list[JobOut]:
    fields = [Job.id, Job.kind, Job.title, Job.status, Job.progress, Job.stage, Job.error, Job.created_at,
              Job.started_at, Job.finished_at]
    slim = literal_column(f"case when jobs.kind = 'video' then jobs.result - {HEAVY_RESULT_KEYS} "
                          "else jobs.result end", Job.result.type).label("result")
    query = select(*fields, slim).order_by(Job.created_at.desc(), Job.id).limit(limit)
    if not everyone:
        query = query.where(Job.user_id == user.id)
    if kind is not None:
        query = query.where(Job.kind == kind)
    return [JobOut(**row._mapping) for row in db.execute(query)]


def job_logs(db: Session, user: User, job_id: uuid.UUID, limit: int = 500) -> list[JobLogOut]:
    get_job(db, user, job_id)
    newest = select(JobLog).where(JobLog.job_id == job_id).order_by(JobLog.id.desc()).limit(limit)
    return [JobLogOut.model_validate(row) for row in reversed(db.scalars(newest).all())]


def cancel_job(db: Session, job: Job) -> Job:
    """Takes effect at once; a worker that is on the job notices within a second and stops."""
    changed = db.execute(
        update(Job).where(Job.id == job.id, Job.status.in_(ACTIVE))
        .values(status="cancelled", stage="Cancelled", finished_at=func.now())
    ).rowcount
    if not changed:
        db.rollback()
        db.refresh(job)
        raise Conflict(f"The job has already {job.status}")
    db.add(JobLog(job_id=job.id, level="INFO", message="Cancelled by the user"))
    db.commit()
    db.refresh(job)
    return job


def count_active(db: Session, user_id: int, kind: str) -> int:
    return db.scalar(select(func.count()).select_from(Job).where(
        Job.user_id == user_id, Job.kind == kind, Job.status.in_(ACTIVE))) or 0


# --------------------------------------------------------------------- used by the worker ---
def lock_key(job_id: uuid.UUID) -> int:
    """Key of the advisory lock that a worker holds for as long as it runs the job."""
    return int.from_bytes(job_id.bytes[:8], signed=True)


def finish(db: Session, job_id: uuid.UUID, status: str, *, stage: str, result: dict | None = None,
           error: str | None = None) -> bool:
    """Close a running job. False when it was cancelled or deleted in the meantime."""
    values: dict[str, Any] = {"status": status, "stage": stage, "error": error, "finished_at": dt.datetime.now(dt.UTC)}
    if result is not None:
        values["result"] = result
    if status == "succeeded":
        values["progress"] = 1.0
    changed = db.execute(update(Job).where(Job.id == job_id, Job.status == "running").values(**values)).rowcount
    if changed:
        db.add(JobLog(job_id=job_id, level="ERROR" if error else "INFO", message=error or stage))
    db.commit()
    return bool(changed)


def running_jobs(db: Session) -> list[uuid.UUID]:
    return list(db.scalars(select(Job.id).where(Job.status == "running")))
