"""Health of every component, for the system page."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import time
from collections.abc import Callable

import psutil
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.core.cache import cached
from backend.core.config import APP_VERSION
from backend.schemas.api import ComponentStatus, ModelVersionOut, SystemStatus
from backend.services import analyst
from backend.services.insights import LABELS, active_models, usage
from backend.worker import APPLICATION_NAME
from shared.config import get_settings
from shared.db.models import Job, Match, Player, Shot, Team

log = logging.getLogger("sentinel.system")
GB = 1024**3
LOW_DISK_GB = 5


def _guard(name: str, check: Callable[[], ComponentStatus]) -> ComponentStatus:
    """A broken component is a result here, not an error. The reason goes to the log."""
    try:
        return check()
    except Exception:
        log.exception("component check failed", extra={"component": name})
        return ComponentStatus(name=name, status="down", detail="The check failed; see the server log")


def _database(db: Session) -> ComponentStatus:
    started = time.perf_counter()
    db.execute(text("select 1"))
    return ComponentStatus(name="Database", status="ok",
                           detail=f"PostgreSQL answers in {1000 * (time.perf_counter() - started):.0f} ms")


def _worker(db: Session) -> ComponentStatus:
    # Workers keep one named connection open for their whole life, so a crash is visible at once.
    alive = db.scalar(text("select count(*) from pg_stat_activity where application_name = :name "
                           "and datname = current_database()"), {"name": APPLICATION_NAME}) or 0
    waiting = db.scalar(select(func.count()).select_from(Job).where(Job.status == "queued")) or 0
    running = db.scalar(select(func.count()).select_from(Job).where(Job.status == "running")) or 0
    load = f"{running} running, {waiting} waiting"
    if alive:
        return ComponentStatus(name="Job worker", status="ok",
                               detail=f"{alive} worker{'s' if alive != 1 else ''} connected, {load}")
    return ComponentStatus(name="Job worker", status="down",
                           detail=f"No worker is connected ({load}). Start one: python -m backend.worker")


def _models(names: set[str]) -> ComponentStatus:
    missing = [label for name, label in LABELS.items() if name not in names]
    if not missing:
        return ComponentStatus(name="Models", status="ok", detail=f"All {len(LABELS)} models are active")
    return ComponentStatus(name="Models", status="degraded" if names else "down",
                           detail=f"{len(LABELS) - len(missing)} of {len(LABELS)} active. Missing: {', '.join(missing)}")


def _disk(free_gb: float) -> ComponentStatus:
    return ComponentStatus(name="Storage", status="ok" if free_gb >= LOW_DISK_GB else "degraded",
                           detail=f"{free_gb:.0f} GB free")


def _analyst() -> ComponentStatus:
    status = analyst.status()
    model = f" ({status.model})" if status.model else ""
    indexed = f"{status.indexed_documents} indexed documents"
    # answering straight from the database is a supported mode, so it is not a fault by itself
    return ComponentStatus(name="AI analyst", status="ok" if status.indexed_documents else "degraded",
                           detail=f"{status.provider}{model}, {indexed}")


def _gpu() -> dict[str, str | bool | None]:
    def build() -> dict[str, str | bool | None]:
        torch = sys.modules.get("torch")  # importing it just for this would take seconds
        if torch is not None and hasattr(torch, "cuda"):
            ready = torch.cuda.is_available()
            return {"gpu": torch.cuda.get_device_name(0) if ready else None, "cuda": ready}
        tool = shutil.which("nvidia-smi")
        if tool is None:
            return {"gpu": None, "cuda": False}
        try:
            out = subprocess.run([tool, "--query-gpu=name", "--format=csv,noheader"],  # noqa: S603
                                 capture_output=True, text=True, timeout=5, check=True).stdout.strip()
        except (subprocess.SubprocessError, OSError):
            return {"gpu": None, "cuda": False}
        return {"gpu": out.splitlines()[0] if out else None, "cuda": bool(out)}

    return cached("gpu", build)


def system_status(db: Session) -> SystemStatus:
    settings = get_settings()
    models = active_models(db)
    free_gb = shutil.disk_usage(settings.runtime_dir).free / GB
    counts = {name: db.scalar(select(func.count()).select_from(table)) or 0
              for name, table in (("matches", Match), ("teams", Team), ("players", Player), ("shots", Shot))}
    counts |= usage(db)
    return SystemStatus(
        version=APP_VERSION, environment=settings.environment,
        components=[
            _guard("Database", lambda: _database(db)), _guard("Job worker", lambda: _worker(db)),
            _guard("Models", lambda: _models({m.name for m in models})), _guard("AI analyst", _analyst),
            _guard("Storage", lambda: _disk(free_gb)),
        ],
        hardware={"cpu": f"{psutil.cpu_count(logical=False)} cores, {psutil.cpu_count()} threads",
                  "ram_gb": round(psutil.virtual_memory().total / GB, 1), **_gpu(), "disk_free_gb": round(free_gb, 1)},
        counts=counts, active_models=[ModelVersionOut.model_validate(m) for m in models],
    )
