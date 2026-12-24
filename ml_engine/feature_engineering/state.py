"""Process-wide cache of the league history used to serve predictions and Elo curves.

The database is the source of truth. A cheap signature query notices results that another process
(the job worker) has ingested, so the API never needs a restart to see them.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import pandas as pd
from sqlalchemy import text

from ml_engine.feature_engineering.match_features import REQUIRED_COLUMNS, LeagueHistory, build_history
from shared.db.session import get_engine

_CHECK_EVERY_SECONDS = 30.0


@dataclass
class ServingState:
    history: LeagueHistory
    teams: dict[int, dict]  # id -> {name, country}
    competitions: dict[int, dict]  # id -> {name, country}

    def latest_year(self, competition_id: int) -> int | None:
        """First calendar year of the latest season with results in this league."""
        years = [t.year for t in self.history.teams.values() if t.competition_id == competition_id]
        return max(years, default=None)


_lock = threading.Lock()
_state: ServingState | None = None
_signature: tuple | None = None
_checked_at = 0.0


def _load(connection) -> ServingState:
    matches = pd.read_sql(text(f"select {', '.join(REQUIRED_COLUMNS)} from matches order by date, id"), connection)  # noqa: S608
    teams = connection.execute(text("select id, name, country from teams")).all()
    competitions = connection.execute(text("select id, name, country from competitions")).all()
    return ServingState(build_history(matches), {i: {"name": n, "country": c} for i, n, c in teams},
                        {i: {"name": n, "country": c} for i, n, c in competitions})


def current_state() -> ServingState:
    global _state, _signature, _checked_at
    with _lock:
        now = time.monotonic()
        if _state is not None and now - _checked_at < _CHECK_EVERY_SECONDS:
            return _state
        with get_engine().connect() as connection:
            signature = tuple(connection.execute(text(
                "select count(*), max(id), max(date), sum(home_goals * 7 + away_goals), "
                "(select count(*) from teams) from matches")).one())
            if _state is None or signature != _signature:
                _state, _signature = _load(connection), signature
        _checked_at = now
        return _state


def refresh() -> None:
    """Forget the cached history. The next call reads the database again."""
    global _state, _signature
    with _lock:
        _state = _signature = None
