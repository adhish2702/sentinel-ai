"""Small deterministic football world: 2 leagues, 8 teams, 2 seasons, 6 players with events.

The English 2015/2016 season is written out by hand, because the expected table, form and averages
in the tests were computed from it on paper. The other seasons follow a fixed formula.
"""

from __future__ import annotations

import datetime as dt
import uuid
from itertools import permutations

from sqlalchemy.orm import Session

from shared.db.models import (
    STAT_COLUMNS,
    Competition,
    Match,
    MatchTeamAnalysis,
    Player,
    PlayerMatchStats,
    PlayerSeasonStats,
    Shot,
    Team,
)

ENGLAND, SPAIN = 1, 2
ARSENAL, BRIGHTON, CHELSEA, DERBY = 1, 2, 3, 4
ALAVES, BETIS, CADIZ, DEPORTIVO = 5, 6, 7, 8
OLD, NEW = "2014/2015", "2015/2016"
TEAMS = {
    ARSENAL: ("Arsenal", "England"), BRIGHTON: ("Brighton", "England"), CHELSEA: ("Chelsea", "England"),
    DERBY: ("Derby", "England"), ALAVES: ("Alavés", "Spain"), BETIS: ("Real Betis", "Spain"),
    CADIZ: ("Cádiz", "Spain"), DEPORTIVO: ("Deportivo", "Spain"),
}
# (date, home, away, home goals, away goals)
ENGLAND_NEW = [
    ("2015-08-08", ARSENAL, BRIGHTON, 2, 0), ("2015-08-08", CHELSEA, DERBY, 1, 1),
    ("2015-08-15", ARSENAL, CHELSEA, 1, 1), ("2015-08-15", DERBY, BRIGHTON, 0, 3),
    ("2015-08-22", ARSENAL, DERBY, 4, 0), ("2015-08-22", BRIGHTON, CHELSEA, 2, 1),
    ("2015-08-29", BRIGHTON, ARSENAL, 1, 0), ("2015-08-29", DERBY, CHELSEA, 2, 2),
    ("2015-09-12", CHELSEA, ARSENAL, 0, 2), ("2015-09-12", BRIGHTON, DERBY, 1, 1),
    ("2015-09-19", DERBY, ARSENAL, 1, 3), ("2015-09-19", CHELSEA, BRIGHTON, 3, 0),
]
OZIL, KEEPER, STRIKER, DEFENDER, PLAYMAKER, SUBSTITUTE = 101, 102, 103, 201, 202, 203
PLAYERS = {
    OZIL: ("Mesut Özil", "Özil", "Germany", "Center Attacking Midfield", "MF", ARSENAL),
    KEEPER: ("Petr Keeper", "Petr Keeper", "Czech Republic", "Goalkeeper", "GK", ARSENAL),
    STRIKER: ("Olivier Striker", "Olivier Striker", "France", "Center Forward", "FW", ARSENAL),
    DEFENDER: ("Łukasz Defender", "Łukasz Defender", "Poland", "Center Back", "DF", BRIGHTON),
    PLAYMAKER: ("Pascal Playmaker", "Pascal Playmaker", "Germany", "Left Wing", "FW", BRIGHTON),
    SUBSTITUTE: ("Sam Substitute", "Sam Substitute", None, "Right Wing", "FW", BRIGHTON),
}
# season totals; minutes are chosen to fall on both sides of the 900 minute threshold
SEASON = {
    OZIL: {"minutes": 1800, "goals": 4, "assists": 10, "xa": 8.0, "xg": 3.0, "shots": 40, "np_goals": 4, "passes": 1000,
           "passes_completed": 850},
    KEEPER: {"minutes": 3420, "saves": 90, "shots_on_target_faced": 120, "goals_conceded": 30, "passes": 800,
             "passes_completed": 500},
    STRIKER: {"minutes": 2700, "goals": 15, "assists": 3, "xg": 12.0, "xa": 1.5, "shots": 90, "np_goals": 14},
    DEFENDER: {"minutes": 3000, "goals": 1, "xg": 0.8, "tackles": 60, "tackles_won": 40, "interceptions": 70},
    PLAYMAKER: {"minutes": 950, "goals": 5, "assists": 5, "xg": 4.0, "xa": 4.0, "shots": 30, "np_goals": 5},
    SUBSTITUTE: {"minutes": 90, "goals": 1, "xg": 0.2, "shots": 1, "np_goals": 1},
}
SEASON_ID = {player: 1000 + n for n, player in enumerate(SEASON)}  # ids of the API's "players"
EVENT_MATCHES = (1, 7)  # Arsenal 2-0 Brighton and Brighton 1-0 Arsenal
GRID = [[round(1 / 96, 6)] * 8 for _ in range(12)]


def _result(home: int, away: int) -> str:
    return "H" if home > away else "A" if home < away else "D"


def _formula_season(first_day: dt.date, teams: list[int]) -> list[tuple]:
    return [((first_day + dt.timedelta(days=7 * n)).isoformat(), home, away, (home * 3 + n) % 4, (away * 2 + n) % 3)
            for n, (home, away) in enumerate(permutations(teams, 2))]


def seed(session: Session) -> None:
    session.add_all([Competition(id=ENGLAND, code="E0", name="Premier League", country="England", statsbomb_id=2),
                     Competition(id=SPAIN, code="SP1", name="La Liga", country="Spain", statsbomb_id=11)])
    session.add_all([Team(id=i, name=name, source_name=name, country=country) for i, (name, country) in TEAMS.items()])
    session.add_all([Player(id=i, name=name, short_name=short, country=country, position=position,
                            position_group=group) for i, (name, short, country, position, group, _) in PLAYERS.items()])
    session.flush()
    _matches(session)
    session.flush()
    _events(session)
    session.flush()
    # explicit ids do not advance the sequences, and tests insert more rows
    for table in ("competitions", "teams", "matches", "player_season_stats"):
        session.connection().exec_driver_sql(
            f"select setval(pg_get_serial_sequence('{table}', 'id'), (select max(id) from {table}))")


def _matches(session: Session) -> None:
    english, spanish = [ARSENAL, BRIGHTON, CHELSEA, DERBY], [ALAVES, BETIS, CADIZ, DEPORTIVO]
    seasons = [
        (ENGLAND, NEW, ENGLAND_NEW), (ENGLAND, OLD, _formula_season(dt.date(2014, 8, 16), english)),
        (SPAIN, OLD, _formula_season(dt.date(2014, 8, 23), spanish)),
        (SPAIN, NEW, _formula_season(dt.date(2015, 8, 22), spanish)),
    ]
    number = 0
    for competition_id, season, fixtures in seasons:
        for day, home, away, home_goals, away_goals in fixtures:
            number += 1
            match = Match(id=number, competition_id=competition_id, season=season, date=dt.date.fromisoformat(day),
                          home_team_id=home, away_team_id=away, home_goals=home_goals, away_goals=away_goals,
                          result=_result(home_goals, away_goals))
            if number in EVENT_MATCHES:
                match.statsbomb_id = 9000 + number
                match.home_shots, match.away_shots = 10, 6
                match.home_shots_on_target, match.away_shots_on_target = 5, 2
                match.home_corners, match.away_corners = 7, 3
                match.home_fouls, match.away_fouls = 9, 11
                match.home_yellows, match.away_yellows, match.home_reds, match.away_reds = 1, 2, 0, 1
                match.home_xg, match.away_xg = 1.5, 0.5
                match.home_possession, match.away_possession = 60.0, 40.0
                match.stadium, match.referee = "Test Ground", "A. Referee"
            session.add(match)


def _events(session: Session) -> None:
    for player_id, totals in SEASON.items():
        _, _, _, position, group, team_id = PLAYERS[player_id]
        session.add(PlayerSeasonStats(
            id=SEASON_ID[player_id], player_id=player_id, competition_id=ENGLAND, season=NEW, team_id=team_id,
            position=position, position_group=group, matches=2, starts=2, touch_grid=GRID,
            **{c: 0 for c in STAT_COLUMNS} | totals))
    for match_id, home, away in ((1, ARSENAL, BRIGHTON), (7, BRIGHTON, ARSENAL)):
        for team_id in (home, away):
            session.add(MatchTeamAnalysis(
                match_id=match_id, team_id=team_id, formation="4-3-3", passes=500, pass_accuracy=80.0, pressures=150,
                ppda=9.5, touch_grid=GRID, pass_network={"nodes": [], "edges": []}))
        for player_id, (_, _, _, position, _, team_id) in PLAYERS.items():
            minutes = 10.0 if player_id == SUBSTITUTE else 90.0
            session.add(PlayerMatchStats(
                player_id=player_id, match_id=match_id, team_id=team_id, position=position,
                started=player_id != SUBSTITUTE, minutes=minutes, **{c: 0 for c in STAT_COLUMNS}
                | {"passes": 40, "passes_completed": 30, "touches": 60}))
    shots = [(1, ARSENAL, STRIKER, 12, True), (1, ARSENAL, OZIL, 40, True), (1, ARSENAL, STRIKER, 70, False),
             (1, BRIGHTON, PLAYMAKER, 55, False), (7, BRIGHTON, PLAYMAKER, 30, True), (7, ARSENAL, OZIL, 80, False)]
    for number, (match_id, team_id, player_id, minute, is_goal) in enumerate(shots, 1):
        session.add(Shot(
            id=uuid.UUID(int=number), match_id=match_id, team_id=team_id, player_id=player_id, period=1 + (minute > 45),
            minute=minute, second=0, x=108.0, y=40.0, xg=0.25, outcome="Goal" if is_goal else "Saved", is_goal=is_goal,
            body_part="Left Foot", technique="Normal", shot_type="Open Play", play_pattern="Regular Play",
            under_pressure=False, first_time=False, one_on_one=False, defenders_in_cone=1, keeper_distance=10.0))
