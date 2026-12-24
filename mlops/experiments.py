"""Read experiment runs from the MLflow store for the API (``api.ExperimentRun``)."""

from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

from shared.config import get_settings

MAX_RUNS = 200


def _sqlite_file(uri: str) -> Path | None:
    return Path(uri.removeprefix("sqlite:///")) if uri.startswith("sqlite:///") else None


def _to_dict(run, experiment: str) -> dict:
    info = run.info
    started = dt.datetime.fromtimestamp(info.start_time / 1000, dt.UTC)
    return {
        "run_id": info.run_id,
        "name": info.run_name or info.run_id[:8],
        "experiment": experiment,
        "status": info.status,
        "started_at": started,
        "duration_seconds": None if info.end_time is None else (info.end_time - info.start_time) / 1000,
        # JSON has no NaN or infinity, and a diverged run may have logged one
        "metrics": {k: v for k, v in run.data.metrics.items() if math.isfinite(v)},
        "params": dict(run.data.params),
        # mlflow.* tags hold machine details such as the user name and script path
        "tags": {k: v for k, v in run.data.tags.items() if not k.startswith("mlflow.")},
    }


def list_runs(limit: int = 50) -> list[dict]:
    """Most recent runs first. An empty or missing store gives an empty list.

    Nothing is created here: opening a missing SQLite store would make MLflow build its whole
    schema inside a read-only API request.
    """
    settings = get_settings()
    uri = settings.resolved_mlflow_uri
    store = _sqlite_file(uri)
    if store is not None and not store.exists():
        return []

    from mlflow.tracking import MlflowClient

    client = MlflowClient(tracking_uri=uri)
    experiment = client.get_experiment_by_name(settings.mlflow_experiment)
    if experiment is None:
        return []
    runs = client.search_runs([experiment.experiment_id], max_results=max(1, min(limit, MAX_RUNS)),
                              order_by=["attributes.start_time DESC"])
    return [_to_dict(run, experiment.name) for run in runs]
