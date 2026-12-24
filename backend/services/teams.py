"""Team page."""

from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.core.cache import ensure_fresh
from backend.core.engines import engine
from backend.core.errors import NotFound
from backend.schemas.api import EloPoint, TeamDetail
from backend.services.dashboard import standings
from backend.services.players import players_of_team
from backend.services.reference import get_team, recent_matches, reference
from shared.db.models import Match

_SEASONS = text("""
    select distinct season, competition_id from matches where home_team_id = :team_id or away_team_id = :team_id
    order by season desc, competition_id
""")

_RECORDS = text("""
    with sides as (
        select true as is_home, home_goals as gf, away_goals as ga, home_shots as shots,
               home_shots_on_target as shots_on_target, home_corners as corners, home_fouls as fouls,
               home_xg as xg, away_xg as xg_against, home_possession as possession
        from matches where home_team_id = :team_id and season = :season and competition_id = :competition_id
        union all
        select false, away_goals, home_goals, away_shots, away_shots_on_target, away_corners, away_fouls,
               away_xg, home_xg, away_possession
        from matches where away_team_id = :team_id and season = :season and competition_id = :competition_id
    )
    select is_home, count(*)::int as played, count(*) filter (where gf > ga)::int as won,
           count(*) filter (where gf = ga)::int as drawn, count(*) filter (where gf < ga)::int as lost,
           coalesce(sum(gf), 0)::int as goals_for, coalesce(sum(ga), 0)::int as goals_against,
           avg(shots)::float as shots, avg(shots_on_target)::float as shots_on_target,
           avg(corners)::float as corners, avg(fouls)::float as fouls, avg(xg)::float as xg,
           avg(xg_against)::float as xg_against, avg(possession)::float as possession
    from sides group by grouping sets ((is_home), ())
""")
_RECORD = ("played", "won", "drawn", "lost", "goals_for", "goals_against")
_AVERAGES = ("shots", "shots_on_target", "corners", "fouls", "xg", "xg_against", "possession")


def team_detail(db: Session, team_id: int, season: str | None) -> TeamDetail:
    ensure_fresh()
    team = get_team(db, team_id)
    played = db.execute(_SEASONS, {"team_id": team_id}).all()
    if not played:
        raise NotFound("This team has no matches")
    season = season or played[0].season
    competition_id = next((p.competition_id for p in played if p.season == season), None)
    if competition_id is None:
        raise NotFound(f"{team.name} has no matches in {season}")

    # the grouping set without a side is the total; early in a season one side can be missing
    records = {r.is_home: r for r in db.execute(
        _RECORDS, {"team_id": team_id, "season": season, "competition_id": competition_id})}

    def record(is_home: bool) -> dict[str, float]:
        row = records.get(is_home)
        return {k: getattr(row, k) if row else 0 for k in _RECORD}

    averages = {k: getattr(records[None], k) for k in _AVERAGES}
    return TeamDetail(
        team=team, season=season, seasons=list(dict.fromkeys(p.season for p in played)),
        competition=reference(db).competitions[competition_id],
        standing=next(r for r in standings(db, competition_id, season) if r.team.id == team_id),
        home_record=record(True), away_record=record(False),
        averages={k: None if v is None else round(v, 2) for k, v in averages.items()},
        elo_history=[EloPoint(**p) for p in engine("ml_engine.feature_engineering.elo", "elo_history")(team_id)],
        recent_matches=recent_matches(db, team_id=team_id, season=season, limit=10),
        top_players=players_of_team(db, team_id, season),
    )


def latest_competition(db: Session, team_id: int) -> int | None:
    return db.scalar(
        select(Match.competition_id).where((Match.home_team_id == team_id) | (Match.away_team_id == team_id))
        .order_by(Match.date.desc()).limit(1)
    )
