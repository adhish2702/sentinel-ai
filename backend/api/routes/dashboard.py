from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from backend.api.deps import DbSession, IdQuery, SeasonQuery
from backend.schemas.api import (
    DashboardSummary,
    LeagueComparisonRow,
    MatchRow,
    PlayerRow,
    PositionGroup,
    StandingRow,
    TrendPoint,
)
from backend.services import dashboard, players, reference

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary")
def summary(db: DbSession, competition_id: IdQuery = None, season: SeasonQuery = None) -> DashboardSummary:
    return dashboard.summary(db, competition_id, season)


@router.get("/dashboard/league-comparison")
def league_comparison(db: DbSession, season: SeasonQuery = None) -> list[LeagueComparisonRow]:
    return dashboard.league_comparison(db, season)


@router.get("/dashboard/trends")
def trends(db: DbSession, competition_id: IdQuery = None) -> list[TrendPoint]:
    return dashboard.trends(db, competition_id)


@router.get("/dashboard/top-players", summary="Leaders on one metric; rates need 900 minutes")
def top_players(
    db: DbSession, metric: Annotated[str, Query(max_length=60)] = "performance_score", competition_id: IdQuery = None,
    position_group: PositionGroup | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[PlayerRow]:
    return players.top_players(
        db, metric=metric, competition_id=competition_id, position_group=position_group, limit=limit)


@router.get("/dashboard/recent-matches")
def recent_matches(
    db: DbSession, competition_id: IdQuery = None, season: SeasonQuery = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[MatchRow]:
    return reference.recent_matches(db, competition_id=competition_id, season=season, limit=limit)


@router.get("/standings", summary="League table from results; the latest season by default")
def standings(
    db: DbSession, competition_id: Annotated[int, Query(ge=1, le=2_147_483_647)], season: SeasonQuery = None
) -> list[StandingRow]:
    return dashboard.standings(db, competition_id, season)
