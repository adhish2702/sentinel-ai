from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from backend.api.deps import DbSession, IdQuery, PageQuery, PageSizeQuery, SearchQuery
from backend.core.errors import Invalid
from backend.schemas.api import (
    ClusterMap,
    HiddenValuePlayer,
    Page,
    PlayerDetail,
    PlayerRow,
    PositionGroup,
    RankedPlayer,
    RankIn,
    SimilarPlayer,
)
from backend.services import players

router = APIRouter(prefix="/players", tags=["players"])


def split(values: list[str]) -> list[str]:
    """Accept both ``?metrics=a,b`` and ``?metrics=a&metrics=b``."""
    return [part.strip() for value in values for part in value.split(",") if part.strip()]


@router.get("", summary="Search and filter players; ids are player seasons")
def list_players(
    db: DbSession, search: SearchQuery = None, competition_id: IdQuery = None, team_id: IdQuery = None,
    position_group: PositionGroup | None = None, cluster: Annotated[str | None, Query(max_length=60)] = None,
    min_minutes: Annotated[int, Query(ge=0, le=4000)] = 0,
    sort: Annotated[str, Query(max_length=60)] = "performance_score", order: Literal["asc", "desc"] = "desc",
    metrics: Annotated[list[str] | None, Query(max_length=20)] = None,
    page: PageQuery = 1, page_size: PageSizeQuery = 25,
) -> Page[PlayerRow]:
    return players.list_players(
        db, search=search, competition_id=competition_id, team_id=team_id, position_group=position_group,
        cluster=cluster, min_minutes=min_minutes, sort=sort, order=order, metrics=split(metrics or []),
        page=page, page_size=page_size)


@router.get("/clusters", summary="Playing-style clusters with their PCA map")
def clusters(db: DbSession) -> ClusterMap:
    return players.clusters(db)


@router.get("/hidden-value")
def hidden_value(
    db: DbSession, position_group: PositionGroup | None = None, competition_id: IdQuery = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[HiddenValuePlayer]:
    return players.hidden_value(db, position_group, competition_id, limit)


@router.get("/compare", summary="Details of up to five players, in the requested order")
def compare(db: DbSession, ids: Annotated[list[str], Query(max_length=10)]) -> list[PlayerDetail]:
    parts = split(ids)
    if not parts or not all(p.isascii() and p.isdigit() and len(p) < 10 for p in parts):
        raise Invalid("ids must be a comma separated list of player ids")
    return players.compare(db, [int(p) for p in parts])


@router.post("/rank", summary="Rank players with your own metric weights")
def rank(db: DbSession, data: RankIn) -> list[RankedPlayer]:
    return players.rank(db, data)


@router.get("/{player_id}")
def player_detail(db: DbSession, player_id: int) -> PlayerDetail:
    return players.player_detail(db, player_id)


@router.get("/{player_id}/similar")
def similar(
    db: DbSession, player_id: int, k: Annotated[int, Query(ge=1, le=50)] = 10, competition_id: IdQuery = None
) -> list[SimilarPlayer]:
    return players.similar(db, player_id, k, competition_id)
