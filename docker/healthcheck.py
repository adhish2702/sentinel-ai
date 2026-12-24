"""Container health check: ``python docker/healthcheck.py api|worker``. Exit code 0 means healthy."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path


def api_is_healthy(url: str = "http://127.0.0.1:8000/api/v1/health") -> bool:
    with urllib.request.urlopen(url, timeout=4) as response:  # noqa: S310 (fixed local address)
        return response.status == 200


def worker_is_healthy() -> bool:
    """A live worker keeps one named connection open for its job locks."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from sqlalchemy import text

    from shared.db import get_engine

    query = text("select count(*) from pg_stat_activity where application_name = 'sentinel-worker'")
    with get_engine().connect() as connection:
        return bool(connection.scalar(query))


if __name__ == "__main__":
    checks = {"api": api_is_healthy, "worker": worker_is_healthy}
    try:
        healthy = checks[sys.argv[1]]()
    except Exception as exc:  # any failure means unhealthy; the text shows up in `docker inspect`
        print(f"{type(exc).__name__}: {exc}")
        healthy = False
    raise SystemExit(0 if healthy else 1)
