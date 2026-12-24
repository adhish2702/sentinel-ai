"""Competitions, teams and match rows: the building blocks of most responses.

There are 5 competitions and under 200 teams, so both are kept as cached lookup tables and every
query returns plain ids. That avoids joins and N+1 loads everywhere else.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from backend.core.cache import cached
from backend.core.errors import NotFound, Unavailable
from backend.core.text import alphabetical, folded
from backend.schemas.api import CompetitionOut, FiltersOut, MatchRow, MetricInfo, Page, TeamRef
from shared.db.models import Competition, Match, PlayerSeasonStats, Team


@dataclass(frozen=True)
class Reference:
    competitions: dict[int, CompetitionOut]
    teams: dict[int, TeamRef]


def reference(db: Session) -> Reference:
    def build() -> Reference:
        with_events = set(db.scalars(select(PlayerSeasonStats.competition_id).distinct()))
        competitions = {
            c.id: CompetitionOut(id=c.id, code=c.code, name=c.name, country=c.country,
                                 has_event_data=c.id in with_events)
            for c in db.scalars(select(Competition).order_by(Competition.id))
        }
        teams = {t.id: TeamRef(id=t.id, name=t.name, country=t.country) for t in db.scalars(select(Team))}
        return Reference(competitions, teams)

    return cached("reference", build)


def get_competition(db: Session, competition_id: int) -> CompetitionOut:
    found = reference(db).competitions.get(competition_id)
    if found is None:
        raise NotFound("Competition not found")
    return found


def get_team(db: Session, team_id: int) -> TeamRef:
    found = reference(db).teams.get(team_id)
    if found is None:
        raise NotFound("Team not found")
    return found


def filters(db: Session) -> FiltersOut:
    from ml_engine.metrics_catalogue import METRICS

    def build() -> FiltersOut:
        seasons = list(db.scalars(select(Match.season).distinct().order_by(Match.season.desc())))
        event_seasons = list(
            db.scalars(select(PlayerSeasonStats.season).distinct().order_by(PlayerSeasonStats.season.desc()))
        )
        data_through = db.scalar(select(func.max(Match.date)))
        if data_through is None:
            raise Unavailable("No match data has been ingested yet")
        return FiltersOut(
            competitions=list(reference(db).competitions.values()), seasons=seasons, event_seasons=event_seasons,
            position_groups=["GK", "DF", "MF", "FW"], data_through=data_through,
            metrics=[MetricInfo.model_validate(m, from_attributes=True) for m in METRICS],
        )

    return cached("filters", build)


def latest_season(db: Session, competition_id: int | None = None) -> str | None:
    def build() -> str | None:
        query = select(func.max(Match.season))
        if competition_id is not None:
            query = query.where(Match.competition_id == competition_id)
        return db.scalar(query)

    return cached(("latest_season", competition_id), build)


# ----------------------------------------------------------------------------------- teams ---
def list_teams(db: Session, competition_id: int | None, season: str | None, search: str | None) -> list[TeamRef]:
    query = select(Team.id).order_by(alphabetical(Team.name))
    if competition_id is not None or season is not None:
        played = _filtered(select(Match.id), competition_id, season).where(
            or_(Match.home_team_id == Team.id, Match.away_team_id == Team.id))
        query = query.where(played.exists())
    teams, needle = reference(db).teams, folded(search or "")
    return [teams[i] for i in db.scalars(query) if i in teams and needle in folded(teams[i].name)]


# --------------------------------------------------------------------------------- matches ---
MATCH_ROW = (
    Match.id, Match.date, Match.season, Match.competition_id, Match.home_team_id, Match.away_team_id,
    Match.home_goals, Match.away_goals, Match.result, Match.home_xg, Match.away_xg, Match.statsbomb_id,
)


def match_fields(ref: Reference, m) -> dict:
    """MatchRow fields from a ``Match`` or from a row of ``MATCH_ROW`` columns."""
    return {
        "id": m.id, "date": m.date, "season": m.season, "competition": ref.competitions[m.competition_id],
        "home_team": ref.teams[m.home_team_id], "away_team": ref.teams[m.away_team_id],
        "home_goals": m.home_goals, "away_goals": m.away_goals, "result": m.result,
        "home_xg": m.home_xg, "away_xg": m.away_xg, "has_events": m.statsbomb_id is not None,
    }


def match_rows(db: Session, query: Select) -> list[MatchRow]:
    ref = reference(db)
    return [MatchRow(**match_fields(ref, m)) for m in db.execute(query)]


def match_rows_by_id(db: Session, ids: Iterable[int]) -> dict[int, MatchRow]:
    ids = set(ids)
    if not ids:
        return {}
    return {m.id: m for m in match_rows(db, select(*MATCH_ROW).where(Match.id.in_(ids)))}


def _filtered(
    query: Select, competition_id: int | None = None, season: str | None = None,
    team_id: int | None = None, has_events: bool | None = None,
) -> Select:
    if competition_id is not None:
        query = query.where(Match.competition_id == competition_id)
    if season is not None:
        query = query.where(Match.season == season)
    if team_id is not None:
        query = query.where(or_(Match.home_team_id == team_id, Match.away_team_id == team_id))
    if has_events is not None:
        query = query.where(Match.statsbomb_id.is_not(None) if has_events else Match.statsbomb_id.is_(None))
    return query


def recent_matches(
    db: Session, *, competition_id: int | None = None, season: str | None = None,
    team_id: int | None = None, limit: int = 10,
) -> list[MatchRow]:
    query = _filtered(select(*MATCH_ROW), competition_id, season, team_id)
    return match_rows(db, query.order_by(Match.date.desc(), Match.id.desc()).limit(limit))


def head_to_head(db: Session, first: int, second: int, limit: int = 10) -> list[MatchRow]:
    query = select(*MATCH_ROW).where(or_(
        (Match.home_team_id == first) & (Match.away_team_id == second),
        (Match.home_team_id == second) & (Match.away_team_id == first),
    ))
    return match_rows(db, query.order_by(Match.date.desc(), Match.id.desc()).limit(limit))


def list_matches(
    db: Session, *, competition_id: int | None, season: str | None, team_id: int | None,
    has_events: bool | None, page: int, page_size: int,
) -> Page[MatchRow]:
    args = (competition_id, season, team_id, has_events)
    total = db.scalar(_filtered(select(func.count()).select_from(Match), *args)) or 0
    query = _filtered(select(*MATCH_ROW), *args).order_by(Match.date.desc(), Match.id.desc())
    items = match_rows(db, query.offset((page - 1) * page_size).limit(page_size))
    return Page[MatchRow](items=items, total=total, page=page, page_size=page_size)
