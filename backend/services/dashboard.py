"""League-wide aggregates, all computed in SQL.

Shots, corners, cards and xG exist only for matches with event data. ``avg`` skips nulls, so those
rates describe the matches that have them and are null when a scope has none.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.core.cache import cached
from backend.schemas.api import DashboardSummary, LeagueComparisonRow, StandingRow, TrendPoint
from backend.services.reference import get_competition, latest_season, reference

_RATES = """
    count(*)::int as matches,
    coalesce(avg(home_goals + away_goals), 0)::float as goals_per_match,
    coalesce(100.0 * avg((result = 'H')::int), 0)::float as home_win_pct,
    coalesce(100.0 * avg((result = 'D')::int), 0)::float as draw_pct,
    coalesce(100.0 * avg((result = 'A')::int), 0)::float as away_win_pct,
    coalesce(100.0 * avg((home_goals > 0 and away_goals > 0)::int), 0)::float as both_scored_pct,
    coalesce(100.0 * avg((home_goals + away_goals > 2)::int), 0)::float as over_2_5_pct
"""
_EVENT_RATES = """
    avg(home_shots + away_shots)::float as shots_per_match,
    avg(home_yellows + away_yellows + home_reds + away_reds)::float as cards_per_match,
    avg(home_xg + away_xg)::float as xg_per_match
"""
# The casts tell PostgreSQL the type of a null parameter, which means "no filter".
_SCOPE = """(cast(:competition_id as int) is null or competition_id = :competition_id)
    and (cast(:season as text) is null or season = :season)"""

# Only the constants above are interpolated; every value is a bound parameter.
_SUMMARY = text(f"""
    select {_RATES}, {_EVENT_RATES}, coalesce(sum(home_goals + away_goals), 0)::int as goals,
           count(statsbomb_id)::int as event_matches, max(date) as data_through
    from matches where {_SCOPE}
""")  # noqa: S608
_SUMMARY_TEAMS = text(f"""
    select count(*) from (
        select home_team_id from matches where {_SCOPE} union select away_team_id from matches where {_SCOPE}) t
""")  # noqa: S608
_SUMMARY_PLAYERS = text(f"select count(distinct player_id) from player_season_stats where {_SCOPE}")  # noqa: S608

_COMPARISON = text(f"""
    select competition_id, {_RATES}, {_EVENT_RATES},
           avg(home_corners + away_corners)::float as corners_per_match,
           (100.0 * sum(home_goals + away_goals) filter (where home_shots + away_shots is not null)
            / nullif(sum(home_shots + away_shots), 0))::float as shot_conversion_pct
    from matches where {_SCOPE} group by competition_id order by competition_id
""")  # noqa: S608
_TRENDS = text(f"""
    select season, competition_id, {_RATES} from matches where {_SCOPE}
    group by season, competition_id order by season, competition_id
""")  # noqa: S608

# Order: points, goal difference, goals scored, then name. Leagues that use head-to-head results
# as first tie-break (Spain, Italy) can therefore differ between teams level on points.
_STANDINGS = text("""
    with sides as (
        select id, date, home_team_id as team_id, home_goals as gf, away_goals as ga from matches
        where competition_id = :competition_id and season = :season
        union all
        select id, date, away_team_id, away_goals, home_goals from matches
        where competition_id = :competition_id and season = :season
    ), numbered as (
        select *, row_number() over (partition by team_id order by date desc, id desc) as recency,
               case when gf > ga then 'W' when gf = ga then 'D' else 'L' end as outcome
        from sides
    ), totals as (
        select team_id, count(*)::int as played,
               count(*) filter (where outcome = 'W')::int as won,
               count(*) filter (where outcome = 'D')::int as drawn,
               count(*) filter (where outcome = 'L')::int as lost,
               sum(gf)::int as goals_for, sum(ga)::int as goals_against,
               array_agg(outcome order by recency desc) filter (where recency <= 5) as form
        from numbered group by team_id
    )
    select t.*, t.goals_for - t.goals_against as goal_difference, 3 * t.won + t.drawn as points,
           row_number() over (order by 3 * t.won + t.drawn desc, t.goals_for - t.goals_against desc,
                              t.goals_for desc, teams.name)::int as position
    from totals t join teams on teams.id = t.team_id order by position
""")


def _scope(competition_id: int | None, season: str | None) -> dict:
    return {"competition_id": competition_id, "season": season}


def _round(row, digits: int = 3) -> dict:
    return {k: round(v, digits) if isinstance(v, float) else v for k, v in row._mapping.items()}


def summary(db: Session, competition_id: int | None = None, season: str | None = None) -> DashboardSummary:
    if competition_id is not None:
        get_competition(db, competition_id)

    def build() -> DashboardSummary:
        scope = _scope(competition_id, season)
        return DashboardSummary(
            **_round(db.execute(_SUMMARY, scope).one()),
            teams=db.scalar(_SUMMARY_TEAMS, scope) or 0, players=db.scalar(_SUMMARY_PLAYERS, scope) or 0,
        )

    return cached(("summary", competition_id, season), build)


def league_comparison(db: Session, season: str | None) -> list[LeagueComparisonRow]:
    def build() -> list[LeagueComparisonRow]:
        competitions = reference(db).competitions
        return [LeagueComparisonRow(competition=competitions[r.competition_id], **_round(r))
                for r in db.execute(_COMPARISON, _scope(None, season))]

    return cached(("comparison", season), build)


def trends(db: Session, competition_id: int | None) -> list[TrendPoint]:
    if competition_id is not None:
        get_competition(db, competition_id)

    def build() -> list[TrendPoint]:
        competitions = reference(db).competitions
        return [TrendPoint(competition=competitions[r.competition_id].name, **_round(r))
                for r in db.execute(_TRENDS, _scope(competition_id, None))]

    return cached(("trends", competition_id), build)


def standings(db: Session, competition_id: int, season: str | None) -> list[StandingRow]:
    get_competition(db, competition_id)
    season = season or latest_season(db, competition_id)

    def build() -> list[StandingRow]:
        teams = reference(db).teams
        rows = db.execute(_STANDINGS, {"competition_id": competition_id, "season": season})
        return [StandingRow(team=teams[r.team_id], **r._mapping) for r in rows]

    return cached(("standings", competition_id, season), build)
