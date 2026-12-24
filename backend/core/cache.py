"""Small in-process TTL cache for read-mostly aggregates.

The worker is another process, so it cannot clear this cache directly. ``data_epoch`` detects that
new results, models or profiles were published and drops everything within a couple of seconds.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable, Hashable
from typing import Any

from sqlalchemy import text

from backend.core.config import get_backend_settings
from shared.config import get_settings
from shared.db import session_scope

log = logging.getLogger("sentinel.cache")

EPOCH_CHECK_SECONDS = 2.0
_EPOCH_SQL = text("""
    select (select max(finished_at) from jobs where kind in ('ingestion', 'training') and status = 'succeeded'),
           (select max(trained_at) from model_versions),
           (select coalesce(sum(id), 0) from model_versions where is_active)
""")

_entries: dict[Hashable, tuple[float, Any]] = {}
_lock = threading.Lock()
_epoch: tuple | None = None
_checked_at = 0.0


def data_epoch() -> tuple:
    metadata = get_settings().processed_dir / "metadata.json"
    exported = metadata.stat().st_mtime_ns if metadata.exists() else 0
    with session_scope() as session:
        return (exported, *session.execute(_EPOCH_SQL).one())


def ensure_fresh() -> None:
    """Drop caches and engine state when the underlying data changed. Cheap enough to call often."""
    global _epoch, _checked_at
    now = time.monotonic()
    with _lock:
        if now - _checked_at < EPOCH_CHECK_SECONDS:
            return
        _checked_at = now
    epoch = data_epoch()
    if _epoch is not None and epoch != _epoch:
        log.info("data changed, caches cleared")
        clear()
        refresh_engine_state()
    _epoch = epoch


def refresh_engine_state() -> None:
    """Only touches the match engine when it is already loaded: otherwise it holds no state."""
    module = sys.modules.get("ml_engine.prediction.match")
    if module is not None:
        module.refresh_state()


def clear() -> None:
    with _lock:
        _entries.clear()


def cached[T](key: Hashable, build: Callable[[], T], ttl: float | None = None) -> T:
    ensure_fresh()
    now = time.monotonic()
    with _lock:
        hit = _entries.get(key)
        if hit and hit[0] > now:
            return hit[1]
    value = build()
    with _lock:
        if len(_entries) > 2000:
            _entries.clear()
        _entries[key] = (now + (ttl or get_backend_settings().cache_ttl_seconds), value)
    return value
