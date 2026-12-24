"""Sliding-window counters in process memory. Good for one API process, which is how we deploy."""

from __future__ import annotations

import math
import threading
import time
from collections import deque

from backend.core.errors import RateLimited


class SlidingWindow:
    def __init__(self, max_keys: int = 10_000) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._max_keys = max_keys

    def _recent(self, key: str, window: float, now: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - window:
            hits.popleft()
        return hits

    def check(self, key: str, limit: int, window: float) -> None:
        """Raise when ``limit`` hits were already recorded inside the window."""
        now = time.monotonic()
        with self._lock:
            hits = self._recent(key, window, now)
            if len(hits) >= limit:
                raise RateLimited(math.ceil(hits[0] + window - now))
            if not hits:
                del self._hits[key]

    def hit(self, key: str) -> None:
        with self._lock:
            if len(self._hits) >= self._max_keys and key not in self._hits:
                # drop the longest-idle key, so that rotating keys cannot exhaust memory
                self._hits.pop(min(self._hits, key=lambda k: self._hits[k][-1] if self._hits[k] else 0.0))
            self._hits.setdefault(key, deque()).append(time.monotonic())

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


limiter = SlidingWindow()
