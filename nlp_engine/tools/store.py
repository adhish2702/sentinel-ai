"""Read-only snapshots of the small reference tables, refreshed every few minutes.

Matches and shots are always queried on demand. Players, teams and season stats are a few thousand
rows, needed as a whole for name resolution and percentiles, so they are kept in memory.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from typing import Any

import pandas as pd
from sqlalchemy import func, select

from shared.db import session_scope
from shared.db.models import (
    STAT_COLUMNS,
    Competition,
    Match,
    Player,
    PlayerProfile,
    PlayerSeasonStats,
    Team,
)

TTL_SECONDS = 300.0
# Percentiles compare a player only with players of the same position group above this many minutes.
MIN_MINUTES = 900

_cache: dict[str, tuple[float, Any]] = {}
_lock = threading.RLock()


def _cached[T](function: Callable[[], T]) -> Callable[[], T]:
    @wraps(function)
    def wrapper() -> T:
        key = f"{function.__module__}.{function.__qualname__}"
        with _lock:
            hit = _cache.get(key)
            if hit and time.monotonic() - hit[0] < TTL_SECONDS:
                return hit[1]
            value = function()
            _cache[key] = (time.monotonic(), value)
            return value

    return wrapper


cached = _cached


def clear_cache() -> None:
    """Forget every snapshot, e.g. after new data was ingested."""
    with _lock:
        _cache.clear()


@dataclass(frozen=True)
class TeamInfo:
    id: int
    name: str
    source_name: str
    country: str


@dataclass(frozen=True)
class CompetitionInfo:
    id: int
    code: str
    name: str
    country: str


@dataclass(frozen=True)
class LeagueSeason:
    competition_id: int
    competition: str
    season: str
    matches: int
    first_date: dt.date
    last_date: dt.date
    event_matches: int


@_cached
def teams() -> dict[int, TeamInfo]:
    with session_scope() as session:
        rows = session.execute(select(Team.id, Team.name, Team.source_name, Team.country))
        return {r.id: TeamInfo(*r) for r in rows}


@_cached
def competitions() -> dict[int, CompetitionInfo]:
    with session_scope() as session:
        rows = session.execute(
            select(Competition.id, Competition.code, Competition.name, Competition.country).order_by(Competition.id)
        )
        return {r.id: CompetitionInfo(*r) for r in rows}


@_cached
def league_seasons() -> list[LeagueSeason]:
    """Coverage straight from the data, so that no text can claim more than what is loaded."""
    query = (
        select(Competition.id, Competition.name, Match.season, func.count(), func.min(Match.date),
               func.max(Match.date), func.count(Match.statsbomb_id))
        .join(Competition, Competition.id == Match.competition_id)
        .group_by(Competition.id, Competition.name, Match.season)
        .order_by(Competition.id, Match.season)
    )
    with session_scope() as session:
        return [LeagueSeason(*row) for row in session.execute(query)]


def seasons() -> list[str]:
    """Every season with results, oldest first."""
    return sorted({s.season for s in league_seasons()})


def event_seasons() -> list[str]:
    """Seasons with player and event data, oldest first."""
    return sorted({s.season for s in league_seasons() if s.event_matches})


def data_through() -> dt.date | None:
    return max((s.last_date for s in league_seasons()), default=None)


@_cached
def season_stats() -> pd.DataFrame:
    """One row per player season, indexed by ``player_season_stats.id``, with every catalogue metric."""
    from ml_engine.metrics_catalogue import metric_frame

    stats = PlayerSeasonStats
    query = (
        select(
            stats.id, stats.player_id, stats.competition_id, stats.team_id, stats.season, stats.position,
            stats.position_group, stats.matches, stats.starts, stats.minutes,
            *(getattr(stats, c) for c in STAT_COLUMNS),
            Player.short_name.label("name"), Player.name.label("full_name"), Player.country,
            Team.name.label("team"), Competition.name.label("competition"),
        )
        .join(Player, Player.id == stats.player_id)
        .join(Team, Team.id == stats.team_id)
        .join(Competition, Competition.id == stats.competition_id)
    )
    with session_scope() as session:
        frame = pd.DataFrame(session.execute(query).mappings().all())
        profiles = session.execute(
            select(PlayerProfile.season_stats_id, PlayerProfile.performance_score, PlayerProfile.cluster_label)
        ).all()
    if frame.empty:
        return frame
    frame = metric_frame(frame)
    known = {p.season_stats_id: p for p in profiles}
    frame["performance_score"] = pd.Series({k: p.performance_score for k, p in known.items()}, dtype=float)
    frame["cluster_label"] = pd.Series({k: p.cluster_label for k, p in known.items()}, dtype=object)
    return frame


@_cached
def percentiles() -> pd.DataFrame:
    """0-100 within position group, for players with enough minutes; 100 is always the good end.

    The recommendation engine's own definition, so that answers and player pages show the same figures.
    """
    from recommendation_engine.scoring import percentile_frame

    frame = season_stats()
    return frame if frame.empty else percentile_frame(frame).loc[frame["minutes"] >= MIN_MINUTES]
