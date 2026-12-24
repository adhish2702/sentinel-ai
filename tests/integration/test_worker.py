"""The queue under concurrency, failure, cancellation and crashes."""

from __future__ import annotations

import datetime as dt
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from backend import worker as worker_module
from backend.services import jobs
from backend.services.storage import dataset_path, video_dir
from backend.worker import CRASHED, JobStopped, Worker
from shared.db import session_scope
from shared.db.models import Dataset, Job, JobLog, Match

API = "/api/v1"


def add_job(kind: str = "drift", **values) -> uuid.UUID:
    with session_scope() as session:
        job = Job(**{"kind": kind, "title": "test", "status": "queued", "payload": {}} | values)
        session.add(job)
        session.flush()
        return job.id


def load(job_id: uuid.UUID) -> Job:
    with session_scope() as session:
        return session.get(Job, job_id)


def messages(job_id: uuid.UUID) -> list[str]:
    with session_scope() as session:
        return list(session.scalars(select(JobLog.message).where(JobLog.job_id == job_id).order_by(JobLog.id)))


@pytest.fixture
def new_worker(clean_database):
    made = []

    def create() -> Worker:
        made.append(Worker())
        return made[-1]

    yield create
    for item in made:
        item.close()


@pytest.fixture
def handler(monkeypatch):
    return lambda function, kind="drift": monkeypatch.setitem(worker_module.HANDLERS, kind, function)


def test_a_job_runs_to_success(new_worker, handler):
    def work(ctx):
        ctx.progress(0.5, "Half way")
        ctx.log("a note")
        return {"answer": 42, "bad": float("nan")}

    handler(work)
    job_id, worker = add_job(), new_worker()
    assert worker.step() is True
    assert worker.step() is False
    job = load(job_id)
    assert (job.status, job.progress, job.result) == ("succeeded", 1.0, {"answer": 42, "bad": None})
    assert job.started_at <= job.finished_at
    assert messages(job_id) == ["Started", "Half way", "a note", "Finished"]


def test_oldest_job_first_and_only_accepted_kinds(clean_database):
    old = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)
    add_job("video", created_at=old)
    second = add_job("drift", created_at=old + dt.timedelta(hours=2))
    first = add_job("drift", created_at=old + dt.timedelta(hours=1))
    worker = Worker(kinds=["drift"])
    try:
        assert [worker.claim().job_id for _ in range(2)] == [first, second]
        assert worker.claim() is None
    finally:
        worker.close()


def test_two_workers_never_claim_the_same_job(new_worker):
    created = {add_job() for _ in range(12)}
    workers = [new_worker(), new_worker()]
    barrier = threading.Barrier(2)

    def drain(worker: Worker) -> list[uuid.UUID]:
        barrier.wait()
        claimed, misses = [], 0
        while misses < 3:
            ctx = worker.claim()
            if ctx is None:
                misses += 1
            else:
                claimed.append(ctx.job_id)
        return claimed

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(drain, workers)
    assert len(first) + len(second) == 12
    assert set(first) | set(second) == created


def test_a_locked_row_is_skipped(new_worker):
    old = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)
    locked, free = add_job(created_at=old), add_job()
    with session_scope() as session:
        session.scalar(select(Job).where(Job.id == locked).with_for_update())
        assert new_worker().claim().job_id == free


def test_failures_are_recorded_and_the_worker_goes_on(new_worker, handler):
    def broken(_ctx):
        raise RuntimeError("secret path C:/internal")

    handler(broken, "video")
    handler(lambda _ctx: (_ for _ in ()).throw(ValueError("The clip is too dark")), "drift")
    hidden, shown, worker = add_job("video"), add_job("drift"), new_worker()
    assert worker.step() and worker.step()
    assert load(hidden).status == "failed"
    assert "secret" not in load(hidden).error and "internal error" in load(hidden).error
    assert (load(shown).status, load(shown).error) == ("failed", "The clip is too dark")
    assert messages(shown)[-1] == "The clip is too dark"


def test_cancellation_stops_a_running_job(new_worker, handler, monkeypatch):
    monkeypatch.setattr(worker_module, "PROGRESS_SECONDS", 0.0)
    reached = []

    def work(ctx):
        with session_scope() as session:
            jobs.cancel_job(session, session.get(Job, ctx.job_id))
        ctx.checked_progress(0.6, "Next step")
        reached.append(True)

    handler(work)
    job_id = add_job()
    new_worker().step()
    assert reached == []
    assert (load(job_id).status, load(job_id).stage, load(job_id).result) == ("cancelled", "Cancelled", None)


def test_a_result_after_cancellation_is_discarded(new_worker, handler):
    def work(ctx):
        with session_scope() as session:
            jobs.cancel_job(session, session.get(Job, ctx.job_id))
        return {"too": "late"}

    handler(work)
    job_id = add_job()
    new_worker().step()
    assert (load(job_id).status, load(job_id).result) == ("cancelled", None)


def test_planned_shutdown_queues_the_job_again(new_worker, handler):
    worker = new_worker()

    def work(ctx):
        worker.stopping.set()
        ctx.checked_progress(0.3, "Working")

    handler(work)
    job_id = add_job()
    worker.step()
    job = load(job_id)
    assert (job.status, job.progress, job.started_at) == ("queued", 0.0, None)


def test_jobs_of_a_dead_worker_are_failed_and_live_ones_kept(new_worker):
    crashed, alive = new_worker(), new_worker()
    lost_id, kept_id = add_job(), add_job()
    assert {crashed.claim().job_id, alive.claim().job_id} == {lost_id, kept_id}
    lost_id, kept_id = (lost_id, kept_id) if load(lost_id).created_at <= load(kept_id).created_at else (kept_id, lost_id)
    observer = new_worker()
    assert observer.reap() == 0
    crashed.close()  # what the server sees when the process dies
    assert observer.reap() == 1
    assert (load(lost_id).status, load(lost_id).error) == ("failed", CRASHED)
    assert load(kept_id).status == "running"


def test_progress_is_throttled(new_worker, handler, monkeypatch):
    monkeypatch.setattr(worker_module, "PROGRESS_SECONDS", 60.0)

    def work(ctx):
        for n in range(200):
            ctx.progress(n / 200, f"Frame {n} of 200")
        return {}

    handler(work)
    job_id = add_job()
    new_worker().step()
    assert messages(job_id) == ["Started", "Frame 0 of 200", "Finished"]


def test_status_reports_a_live_worker(client, auth_headers, new_worker):
    def state() -> str:
        parts = client.get(f"{API}/system/status", headers=auth_headers).json()["components"]
        return next(p["status"] for p in parts if p["name"] == "Job worker")

    before = state()
    new_worker().step()
    assert (before, state()) == ("down", "ok")


# ------------------------------------------------------------------------------- handlers ---
def test_video_handler(new_worker, fake_engine, isolated_storage):
    class AnalysisCancelled(RuntimeError):
        pass

    class VideoOptions:
        pass

    def analyse_video(source, out_dir, options, on_progress, should_cancel):
        assert source.name == "source.mp4" and out_dir.is_dir()
        on_progress(0.5, "Tracking")
        (out_dir / "annotated.mp4").write_bytes(b"video")
        if source.read_bytes() == b"cancel":
            raise AnalysisCancelled
        return {"summary": {}}

    fake_engine("computer_vision.pipeline", analyse_video=analyse_video, VideoOptions=VideoOptions,
                AnalysisCancelled=AnalysisCancelled)
    for content, status, kept in ((b"fine", "succeeded", True), (b"cancel", "queued", False)):
        job_id = add_job("video", payload={"source": "../../source.mp4"})  # only the name part is used
        folder = video_dir(job_id)
        folder.mkdir(parents=True)
        (folder / "source.mp4").write_bytes(content)
        new_worker().step()
        assert load(job_id).status == status
        assert (folder / "output" / "annotated.mp4").exists() is kept


def test_training_and_drift_handlers(new_worker, fake_engine):
    def run_pipeline(name, on_progress):
        on_progress(0.5, f"Training {name}")
        return {"trained": [name]}

    fake_engine("mlops.train", run_pipeline=run_pipeline)
    fake_engine("mlops.drift", run_drift_report=lambda on_progress: {
        "generated_at": "2026-01-01", "dataset_drift": False, "drifted_share": 0.1, "features": ["large"]})
    training, drift = add_job("training", payload={"pipeline": "xg"}), add_job("drift")
    worker = new_worker()
    assert worker.step() and worker.step()
    assert load(training).result == {"trained": ["xg"]}
    assert load(drift).result == {"generated_at": "2026-01-01", "dataset_drift": False, "drifted_share": 0.1}


def test_ingestion_end_to_end(client, admin_headers, new_worker, fake_engine, isolated_storage):
    """A real CSV through the real cleaning and upsert code, on the test database."""
    refreshed = []
    fake_engine("ml_engine.prediction.match", refresh_state=lambda: refreshed.append(True))
    text = ("Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR\n"
            "E0,20/08/2016,Arsenal,Derby,2,1,H\nE0,20/08/2016,Chelsea,Brighton,0,0,D\n")
    with session_scope() as session:
        before = session.scalar(select(func.max(Match.id)))
    params = {"competition_id": 1, "season": "2016/2017"}
    assert client.get(f"{API}/standings", headers=admin_headers, params=params).json() == []

    row = client.post(f"{API}/datasets", headers=admin_headers, files={"file": ("week.csv", text)}).json()
    job = client.post(f"{API}/datasets/{row['id']}/ingest", headers=admin_headers).json()
    try:
        assert new_worker().step() is True
        done = client.get(f"{API}/jobs/{job['id']}", headers=admin_headers).json()
        assert done["status"] == "succeeded", done["error"]
        assert done["result"]["matches"] == 2
        assert refreshed == [True]
        assert (isolated_storage.parent / "data" / "processed" / "matches.parquet").exists()

        from backend.core import cache
        cache._checked_at = 0.0  # the API looks for changes every two seconds; do not wait for it
        table = client.get(f"{API}/standings", headers=admin_headers, params=params).json()
        assert [(r["team"]["name"], r["points"]) for r in table] == [
            ("Arsenal", 3), ("Brighton", 1), ("Chelsea", 1), ("Derby", 0)]
        with session_scope() as session:
            assert session.get(Dataset, row["id"]).status == "ingested"
    finally:
        with session_scope() as session:
            session.execute(Match.__table__.delete().where(Match.id > before))


def test_ingestion_of_a_missing_file_fails_clearly(new_worker, fake_engine, db_session):
    fake_engine("ml_engine.prediction.match", refresh_state=lambda: None)
    db_session.add(Dataset(id=77, name="gone", kind="match_results", origin="upload", stored_path="gone.csv",
                           profile={}, status="validated"))
    db_session.commit()
    job_id = add_job("ingestion", payload={"dataset_id": 77})
    new_worker().step()
    assert (load(job_id).status, load(job_id).error) == ("failed", "The uploaded file no longer exists")


def test_dataset_path_cannot_leave_its_folder(isolated_storage):
    for name in ("../../.env", "", ".", "/etc/passwd", "sub/file.csv"):
        assert dataset_path(name) is None
    assert dataset_path("abc.csv") is not None


def test_stopping_is_not_a_failure():
    assert not issubclass(JobStopped, ValueError)
