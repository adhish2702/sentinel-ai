"""Thin MLflow wrapper so that every training script logs runs the same way."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager

from shared.config import get_settings

log = logging.getLogger("sentinel.tracking")


def _flatten(values: dict, prefix: str = "") -> dict:
    out = {}
    for key, value in values.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(_flatten(value, f"{name}."))
        else:
            out[name] = value
    return out


def configure():
    os.environ.setdefault("GIT_PYTHON_REFRESH", "quiet")
    import mlflow

    settings = get_settings()
    settings.runtime_dir.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(settings.resolved_mlflow_uri)
    if mlflow.get_experiment_by_name(settings.mlflow_experiment) is None:
        mlflow.create_experiment(settings.mlflow_experiment, artifact_location=settings.mlflow_artifact_root)
    mlflow.set_experiment(settings.mlflow_experiment)
    return mlflow


class Run:
    def __init__(self, mlflow, run_id: str) -> None:
        self._mlflow, self.run_id = mlflow, run_id

    def params(self, values: dict) -> None:
        self._mlflow.log_params({k: str(v)[:500] for k, v in _flatten(values).items()})

    def metrics(self, values: dict, step: int | None = None) -> None:
        numeric = {k: float(v) for k, v in _flatten(values).items() if isinstance(v, (int, float))}
        self._mlflow.log_metrics(numeric, step=step)

    def report(self, payload: dict, name: str = "report.json") -> None:
        self._mlflow.log_dict(payload, name)


@contextmanager
def tracked_run(name: str, *, model: str, tags: dict | None = None) -> Iterator[Run]:
    mlflow = configure()
    with mlflow.start_run(run_name=name, tags={"model": model, **(tags or {})}) as active:
        yield Run(mlflow, active.info.run_id)
