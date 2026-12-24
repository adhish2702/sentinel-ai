"""Model registry: artifacts on disk under ``models_dir``, metadata in ``model_versions``.

Exactly one version per model name is active. Serving code calls ``load_active(name)``, which is
cached and refreshed automatically when another version is activated.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path
from typing import Any

import joblib
from sqlalchemy import select, update

from shared.config import get_settings
from shared.db import session_scope
from shared.db.models import ModelVersion


class ModelNotTrained(RuntimeError):
    """No active version exists. The API maps this to HTTP 503 with a clear message."""


_cache: dict[str, tuple[int, Any]] = {}
_lock = threading.Lock()


def new_version() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y%m%d-%H%M%S")


def data_version() -> str:
    path = get_settings().processed_dir / "metadata.json"
    return json.loads(path.read_text())["data_version"] if path.exists() else "unknown"


def artifact_dir(name: str, version: str) -> Path:
    path = get_settings().models_dir / name / version
    path.mkdir(parents=True, exist_ok=True)
    return path


def register(
    *, name: str, version: str, algorithm: str, task: str, metrics: dict, params: dict,
    report: dict | None = None, bundle: Any = None, artifact_name: str = "model.joblib",
    mlflow_run_id: str | None = None, activate: bool = True,
) -> int:
    """Persist ``bundle`` with joblib (or register a file you already wrote as ``artifact_name``)."""
    path = artifact_dir(name, version) / artifact_name
    if bundle is not None:
        joblib.dump(bundle, path, compress=3)
    if not path.exists():
        raise FileNotFoundError(path)
    with session_scope() as session:
        if activate:
            session.execute(update(ModelVersion).where(ModelVersion.name == name).values(is_active=False))
        row = ModelVersion(
            name=name, version=version, algorithm=algorithm, task=task, metrics=metrics, params=params,
            report=report or {}, artifact_path=f"{name}/{version}/{artifact_name}",
            mlflow_run_id=mlflow_run_id, data_version=data_version(), is_active=activate,
        )
        session.add(row)
        session.flush()
        return row.id


def activate(model_id: int) -> ModelVersion:
    with session_scope() as session:
        row = session.get(ModelVersion, model_id)
        if row is None:
            raise LookupError(model_id)
        session.execute(update(ModelVersion).where(ModelVersion.name == row.name).values(is_active=False))
        row.is_active = True
        return row


def active_version(name: str) -> ModelVersion:
    with session_scope() as session:
        row = session.scalar(select(ModelVersion).where(ModelVersion.name == name, ModelVersion.is_active))
        if row is None:
            raise ModelNotTrained(f"Model '{name}' has no active version. Run: python -m mlops.train")
        return row


def artifact_path(row: ModelVersion) -> Path:
    return get_settings().models_dir / row.artifact_path


def load_active(name: str, loader=joblib.load) -> tuple[ModelVersion, Any]:
    """Return (registry row, loaded artifact). ``loader`` receives the artifact path."""
    row = active_version(name)
    with _lock:
        cached = _cache.get(name)
        if cached and cached[0] == row.id:
            return row, cached[1]
        model = loader(artifact_path(row))
        _cache[name] = (row.id, model)
        return row, model
