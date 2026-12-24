from __future__ import annotations

from fastapi import APIRouter

from backend.api.deps import DbSession, IdQuery, PageQuery, PageSizeQuery, SearchQuery, SeasonQuery
from backend.schemas.api import MatchDetail, MatchRow, Page, TeamDetail, TeamRef
from backend.services import matches, reference, teams

router = APIRouter()


@router.get("/teams", tags=["teams"])
def list_teams(
    db: DbSession, competition_id: IdQuery = None, season: SeasonQuery = None, search: SearchQuery = None
) -> list[TeamRef]:
    return reference.list_teams(db, competition_id, season, search)


@router.get("/teams/{team_id}", tags=["teams"], summary="Team page; the latest season by default")
def team_detail(db: DbSession, team_id: int, season: SeasonQuery = None) -> TeamDetail:
    return teams.team_detail(db, team_id, season)


@router.get("/matches", tags=["matches"], summary="Matches, newest first")
def list_matches(
    db: DbSession, competition_id: IdQuery = None, season: SeasonQuery = None, team_id: IdQuery = None,
    has_events: bool | None = None, page: PageQuery = 1, page_size: PageSizeQuery = 25,
) -> Page[MatchRow]:
    return reference.list_matches(db, competition_id=competition_id, season=season, team_id=team_id,
                                  has_events=has_events, page=page, page_size=page_size)


@router.get("/matches/{match_id}", tags=["matches"])
def match_detail(db: DbSession, match_id: int) -> MatchDetail:
    return matches.match_detail(db, match_id)
