"""Background worker. Run with: python -m backend.worker [--kinds video,training] [--once]

Any number of workers can run at the same time. A worker claims a queued job with
SELECT ... FOR UPDATE SKIP LOCKED and then holds a PostgreSQL advisory lock for that job on a
dedicated connection. The lock disappears by itself when the process or its host dies, so another
worker can tell a crashed job from a slow one without guessing from timestamps.
"""

from __future__ import annotations

import argparse
import logging
import signal
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from contextlib import suppress
from pathlib import Path

from sqlalchemy import Connection, func, select, text, update
from sqlalchemy.exc import SQLAlchemyError

from backend.core.config import get_backend_settings
from backend.core.jsonsafe import json_safe
from backend.core.logging import configure_logging
from backend.services import jobs
from backend.services.storage import dataset_path, remove_tree, video_dir
from shared.config import get_settings
from shared.db import get_engine, session_scope
from shared.db.models import Dataset, Job, JobLog
from shared.registry import ModelNotTrained

log = logging.getLogger("sentinel.worker")

APPLICATION_NAME = "sentinel-worker"  # the API finds live workers by it in pg_stat_activity
PROGRESS_SECONDS = 1.0
REAP_SECONDS = 30.0
CRASHED = "The worker stopped while this job was running. Start it again."


class JobStopped(Exception):
    """Raised inside a handler when its job was cancelled or the worker is shutting down."""


class JobContext:
    """What a handler may do with its job: report progress, write log lines, ask whether to stop."""

    def __init__(self, job_id: uuid.UUID, kind: str, payload: dict, stopping: threading.Event) -> None:
        self.job_id, self.kind, self.payload = job_id, kind, payload
        self.stopping = stopping
        self.lost = False  # cancelled, deleted, or taken over
        self._written_at = 0.0
        self._checked_at = time.monotonic()
        self._progress, self._stage = 0.0, ""

    def log(self, message: str, level: str = "INFO") -> None:
        with session_scope() as session:
            session.add(JobLog(job_id=self.job_id, level=level, message=message[:2000]))

    def progress(self, fraction: float, stage: str) -> None:
        """Store progress at most once a second, and every change of stage."""
        self._progress = max(self._progress, min(1.0, max(0.0, float(fraction))))
        stage, now = stage[:120], time.monotonic()
        # "Frame 12 of 300" style stages change constantly: digits do not make a new stage
        changed = _without_digits(stage) != _without_digits(self._stage)
        if not changed and now - self._written_at < PROGRESS_SECONDS:
            return
        self._stage, self._written_at, self._checked_at = stage, now, now
        with session_scope() as session:
            alive = session.execute(update(Job).where(Job.id == self.job_id, Job.status == "running")
                                    .values(progress=self._progress, stage=stage)).rowcount
            if alive and changed:
                session.add(JobLog(job_id=self.job_id, level="INFO", message=stage))
        self.lost = self.lost or not alive

    def should_stop(self) -> bool:
        """Cancelled by its owner, or the worker is shutting down. Asks the database once a second."""
        now = time.monotonic()
        if not self.lost and now - self._checked_at >= PROGRESS_SECONDS:
            self._checked_at = now
            with session_scope() as session:
                self.lost = session.scalar(select(Job.status).where(Job.id == self.job_id)) != "running"
        return self.lost or self.stopping.is_set()

    def checked_progress(self, fraction: float, stage: str) -> None:
        """Progress callback for engines that stop when the callback raises."""
        self.progress(fraction, stage)
        if self.should_stop():
            raise JobStopped


def _without_digits(value: str) -> str:
    return "".join(ch for ch in value if not ch.isdigit())


# ------------------------------------------------------------------------------- handlers ---
def run_video(ctx: JobContext) -> dict:
    from computer_vision.pipeline import AnalysisCancelled, VideoOptions, analyse_video

    folder = video_dir(ctx.job_id)
    output = folder / "output"
    remove_tree(output)  # from an interrupted attempt
    output.mkdir(parents=True)
    source = folder / Path(ctx.payload["source"]).name
    try:
        # model, device and frame limit come from the shared settings and the model registry
        return analyse_video(source, output, VideoOptions(), ctx.progress, ctx.should_stop)
    except AnalysisCancelled as exc:
        remove_tree(output)
        raise JobStopped from exc
    except BaseException:
        remove_tree(output)
        raise


def run_training(ctx: JobContext) -> dict:
    from mlops.train import run_pipeline

    return run_pipeline(ctx.payload["pipeline"], ctx.checked_progress)


def run_ingestion(ctx: JobContext) -> dict:
    from ml_engine.data.ingest import export_processed, upsert_results
    from ml_engine.data.results import clean_results, read_results_csv
    from ml_engine.prediction.match import refresh_state

    with session_scope() as session:
        dataset = session.get(Dataset, ctx.payload["dataset_id"])
        path = dataset_path(dataset.stored_path or "") if dataset else None
    if path is None or not path.exists():
        raise ValueError("The uploaded file no longer exists")
    ctx.checked_progress(0.1, "Validating")
    frame, report = clean_results(read_results_csv(path))
    if not report.ok:
        raise ValueError("; ".join(i["message"] for i in report.issues if i["severity"] == "error"))
    for issue in report.issues:
        ctx.log(f"{issue['message']} ({issue['rows']} rows)", "WARNING")
    ctx.checked_progress(0.3, f"Saving {len(frame)} matches")
    with session_scope() as session:
        rows = upsert_results(session, frame)
        session.get(Dataset, ctx.payload["dataset_id"]).status = "ingested"
    # From here on the results are stored: finish instead of stopping, so files and tables agree.
    ctx.progress(0.7, "Exporting data files")
    exported = export_processed()
    refresh_state()
    return {"matches": rows, "rows_read": report.rows_in, "duplicates": report.duplicates,
            "issues": report.issues, "data_version": exported["data_version"]}


def run_drift(ctx: JobContext) -> dict:
    from mlops.drift import run_drift_report

    report = run_drift_report(ctx.checked_progress)
    return {k: report[k] for k in ("generated_at", "dataset_drift", "drifted_share")}


HANDLERS: dict[str, Callable[[JobContext], dict]] = {
    "video": run_video, "training": run_training, "ingestion": run_ingestion, "drift": run_drift,
}


def public_error(kind: str, exc: Exception) -> str:
    """Message for the job page. Only errors meant for people are shown in full."""
    if isinstance(exc, (ValueError, ModelNotTrained)):
        return str(exc)[:1000]
    if kind != "video":  # these jobs belong to administrators, who need the reason
        return f"{type(exc).__name__}: {exc}"[:1000]
    return "The analysis failed because of an internal error. The details are in the server log."


# --------------------------------------------------------------------------------- worker ---
class Worker:
    def __init__(self, kinds: Sequence[str] = jobs.KINDS) -> None:
        self.kinds = tuple(kinds)
        self.stopping = threading.Event()
        self._lock_connection: Connection | None = None
        self._reaped_at = 0.0

    def _locks(self) -> Connection:
        """Dedicated connection that owns this worker's advisory locks and announces it is alive."""
        if self._lock_connection is None or self._lock_connection.closed or self._lock_connection.invalidated:
            connection = get_engine().connect().execution_options(isolation_level="AUTOCOMMIT")
            connection.execute(text("select set_config('application_name', :name, false)"), {"name": APPLICATION_NAME})
            self._lock_connection = connection
        return self._lock_connection

    def _try_lock(self, job_id: uuid.UUID) -> bool:
        return bool(self._locks().scalar(text("select pg_try_advisory_lock(:key)"), {"key": jobs.lock_key(job_id)}))

    def _unlock(self, job_id: uuid.UUID) -> None:
        self._locks().execute(text("select pg_advisory_unlock(:key)"), {"key": jobs.lock_key(job_id)})

    def claim(self) -> JobContext | None:
        with session_scope() as session:
            job = session.scalar(
                select(Job).where(Job.status == "queued", Job.kind.in_(self.kinds))
                .order_by(Job.created_at, Job.id).limit(1).with_for_update(skip_locked=True))
            # The lock is taken before "running" becomes visible, so no one can see an unowned job.
            if job is None or not self._try_lock(job.id):
                return None
            job.status, job.stage, job.started_at = "running", "Starting", func.now()
            session.add(JobLog(job_id=job.id, level="INFO", message="Started"))
            return JobContext(job.id, job.kind, dict(job.payload), self.stopping)

    def run(self, ctx: JobContext) -> None:
        started = time.perf_counter()
        fields = {"job_id": str(ctx.job_id), "kind": ctx.kind}
        log.info("job started", extra=fields)
        try:
            result = json_safe(HANDLERS[ctx.kind](ctx))
            with session_scope() as session:
                saved = jobs.finish(session, ctx.job_id, "succeeded", stage="Finished", result=result)
            outcome = "succeeded" if saved else "discarded"
        except JobStopped:
            outcome = "cancelled" if ctx.lost else "requeued"
            if not ctx.lost:
                self._requeue(ctx)
        except Exception as exc:  # the boundary of a job: recorded, never fatal for the worker
            log.exception("job failed", extra=fields)
            with session_scope() as session:
                jobs.finish(session, ctx.job_id, "failed", stage="Failed", error=public_error(ctx.kind, exc))
            outcome = "failed"
        finally:
            self._unlock(ctx.job_id)
        self._discard_deleted(ctx)
        log.info("job ended", extra={**fields, "outcome": outcome, "seconds": round(time.perf_counter() - started, 1)})

    @staticmethod
    def _requeue(ctx: JobContext) -> None:
        """A planned shutdown is not the user's problem: the next worker starts the job again."""
        with session_scope() as session:
            session.execute(update(Job).where(Job.id == ctx.job_id, Job.status == "running").values(
                status="queued", progress=0.0, stage="Waiting for a worker", started_at=None))
            session.add(JobLog(job_id=ctx.job_id, level="WARNING", message="The worker was stopped; queued again"))

    @staticmethod
    def _discard_deleted(ctx: JobContext) -> None:
        """A video that was cancelled and deleted while we still had its files open."""
        if ctx.kind == "video" and ctx.lost:
            with session_scope() as session:
                if session.get(Job, ctx.job_id) is None:
                    remove_tree(video_dir(ctx.job_id))

    def reap(self) -> int:
        """Fail jobs that are marked as running although no worker holds their lock."""
        with session_scope() as session:
            running = jobs.running_jobs(session)
        reaped = 0
        for job_id in running:
            if not self._try_lock(job_id):
                continue  # its worker is alive
            try:
                with session_scope() as session:
                    reaped += jobs.finish(session, job_id, "failed", stage="Failed", error=CRASHED)
            finally:
                self._unlock(job_id)
        if reaped:
            log.warning("failed jobs of a crashed worker", extra={"count": reaped})
        return reaped

    def step(self) -> bool:
        """One round: clean up now and then, then run at most one job. True when a job was run."""
        if time.monotonic() - self._reaped_at >= REAP_SECONDS or not self._reaped_at:
            self._reaped_at = time.monotonic()
            self.reap()
        self._locks().execute(text("select 1"))  # notices a lost connection while idle
        ctx = self.claim()
        if ctx is None:
            return False
        self.run(ctx)
        return True

    def close(self) -> None:
        if self._lock_connection is not None:
            with suppress(SQLAlchemyError):
                self._lock_connection.invalidate()  # really disconnect, so that locks and name vanish
                self._lock_connection.close()
            self._lock_connection = None

    def loop(self, parent_pid: int | None = None) -> None:
        import psutil

        poll = get_backend_settings().worker_poll_seconds
        log.info("worker ready", extra={"kinds": list(self.kinds)})
        while not self.stopping.is_set():
            if parent_pid is not None and not psutil.pid_exists(parent_pid):
                log.info("the API process is gone, stopping")
                break
            try:
                if self.step():
                    continue
            except SQLAlchemyError:
                log.exception("database problem, retrying")
                self.close()
                self.stopping.wait(5)
            self.stopping.wait(poll)
        self.close()
        log.info("worker stopped")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kinds", default=",".join(jobs.KINDS), help="comma separated job kinds to accept")
    parser.add_argument("--once", action="store_true", help="run the queued jobs and exit")
    parser.add_argument("--parent-pid", type=int, help="exit when this process is gone")
    args = parser.parse_args(argv)
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    if not kinds or not set(kinds) <= HANDLERS.keys():
        parser.error(f"--kinds must be a subset of: {', '.join(HANDLERS)}")

    configure_logging(get_settings().log_level)
    get_settings().ensure_dirs()
    worker = Worker(kinds)
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: worker.stopping.set())
    if args.once:
        while worker.step():
            pass
        worker.close()
        return
    worker.loop(args.parent_pid)


if __name__ == "__main__":
    main()
