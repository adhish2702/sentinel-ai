from types import SimpleNamespace

import pytest

from backend.schemas.api import ExperimentRun
from mlops.experiments import _to_dict, list_runs
from shared.config import get_settings


@pytest.fixture
def store(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "runtime_dir", tmp_path)
    monkeypatch.setattr(settings, "mlflow_tracking_uri", "")
    return tmp_path


def test_missing_store_is_empty_and_stays_missing(store):
    assert list_runs() == []
    assert not (store / "mlflow.db").exists()


def test_run_fields_are_clean_and_fit_the_api():
    info = SimpleNamespace(run_id="0123456789ab", run_name=None, status="RUNNING", start_time=1_700_000_000_000, end_time=None)
    data = SimpleNamespace(metrics={"loss": 0.5, "diverged": float("inf")}, params={"depth": "3"},
                           tags={"model": "xg", "mlflow.user": "someone", "mlflow.source.name": "C:/private/path"})
    run = ExperimentRun(**_to_dict(SimpleNamespace(info=info, data=data), "sentinel-ai"))
    assert run.name == "01234567" and run.duration_seconds is None and run.started_at.year == 2023
    assert run.metrics == {"loss": 0.5} and run.tags == {"model": "xg"}


@pytest.mark.slow  # builds a real MLflow store
def test_runs_are_listed_newest_first(store):
    from shared.tracking import configure, tracked_run

    configure()
    assert list_runs() == []  # the experiment exists, without runs
    for index in range(3):
        with tracked_run(f"run-{index}", model="xg", tags={"stage": "test"}) as run:
            run.params({"depth": index})
            run.metrics({"loss": 0.5 - index / 10, "diverged": float("nan")})
    runs = [ExperimentRun(**row) for row in list_runs()]
    assert [r.name for r in runs] == ["run-2", "run-1", "run-0"]
    newest = runs[0]
    assert newest.metrics == {"loss": pytest.approx(0.3)}
    assert newest.params == {"depth": "2"} and newest.tags == {"model": "xg", "stage": "test"}
    assert newest.status == "FINISHED" and newest.duration_seconds >= 0 and newest.experiment == "sentinel-ai"
    assert len(list_runs(limit=2)) == 2
