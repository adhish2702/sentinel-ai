"""Pre-match features built strictly from matches played before the day of the fixture.

One ``LeagueHistory`` object is updated match by match. Training walks through history and asks it
for features before each match day; serving asks the same object about a future fixture. Both use
``features_for``, so training and serving cannot drift apart. All matches of a day are described
before any of them is added, so matches on the same day never inform each other.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import deque
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml_engine.feature_engineering.elo import RatingParams, between_seasons, elo_change

FORM_LONG, FORM_SHORT, VENUE_WINDOW = 10, 5, 8
MIN_FORM_MATCHES = 3  # fewer than this and a rolling average is reported as missing
MAX_REST_DAYS = 21
CONGESTION_DAYS = 30
HEAD_TO_HEAD_YEARS = 6
LEAGUE_WINDOW = 380  # about one season
NEUTRAL_REST_DAYS = 7  # used for a fixture without a date

REQUIRED_COLUMNS = ["id", "competition_id", "season", "date", "home_team_id", "away_team_id",
                    "home_goals", "away_goals", "home_goals_ht", "away_goals_ht"]


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    group: str
    description: str


def _pair(key: str, label: str, group: str, description: str) -> list[Feature]:
    return [Feature(f"home_{key}", f"Home side: {label}", group, description),
            Feature(f"away_{key}", f"Away side: {label}", group, description)]


FEATURES: list[Feature] = [
    Feature("elo_diff", "Elo rating gap", "Strength", "Home rating minus away rating, home advantage not included."),
    Feature("elo_trend_diff", "Rating trend gap", "Strength",
            "Change of rating over the last 10 matches, home side minus away side."),
    *_pair("rating_goals", "goals expected from ratings", "Strength",
           "Goals expected from opponent-adjusted attack and defence ratings."),
    *_pair("points_5", "points per match, last 5", "Form", "Average points over the last 5 league matches."),
    *_pair("points_10", "points per match, last 10", "Form", "Average points over the last 10 league matches."),
    *_pair("goals_for_5", "goals scored, last 5", "Goals", "Average goals scored over the last 5 league matches."),
    *_pair("goals_against_5", "goals conceded, last 5", "Goals",
           "Average goals conceded over the last 5 league matches."),
    *_pair("goals_for_10", "goals scored, last 10", "Goals", "Average goals scored over the last 10 league matches."),
    *_pair("goals_against_10", "goals conceded, last 10", "Goals",
           "Average goals conceded over the last 10 league matches."),
    *_pair("half_time_diff_10", "half-time goal difference, last 10", "Goals",
           "Average goal difference at half time over the last 10 league matches."),
    *_pair("clean_sheets_10", "clean sheet rate, last 10", "Goals",
           "Share of the last 10 league matches without conceding."),
    Feature("home_venue_points", "Home side: points per home match", "Venue",
            f"Average points in the last {VENUE_WINDOW} home matches."),
    Feature("away_venue_points", "Away side: points per away match", "Venue",
            f"Average points in the last {VENUE_WINDOW} away matches."),
    Feature("home_venue_goal_diff", "Home side: goal difference at home", "Venue",
            f"Average goal difference in the last {VENUE_WINDOW} home matches."),
    Feature("away_venue_goal_diff", "Away side: goal difference away", "Venue",
            f"Average goal difference in the last {VENUE_WINDOW} away matches."),
    *_pair("season_points", "points per match this season", "Form",
           "Average points this season, missing before the third match."),
    *_pair("rest_days", "days since last league match", "Schedule",
           f"Capped at {MAX_REST_DAYS}. Cup and European matches are not in the data."),
    *_pair("matches_30d", "league matches in the last 30 days", "Schedule", "League fixture congestion."),
    *_pair("promoted", "new to the league this season", "Context", "1 if the team was not in this league last season."),
    Feature("season_matches", "Matches played this season", "Context", "Average of the two sides."),
    Feature("h2h_goal_diff", "Head-to-head goal difference", "Head to head",
            f"Average goal difference for the home side in up to 6 meetings over {HEAD_TO_HEAD_YEARS} years, "
            "pulled towards zero when there are few."),
    Feature("league_home_win_rate", "League home win rate", "League", f"Last {LEAGUE_WINDOW} league matches."),
    Feature("league_draw_rate", "League draw rate", "League", f"Last {LEAGUE_WINDOW} league matches."),
    Feature("league_goals", "League goals per match", "League", f"Last {LEAGUE_WINDOW} league matches."),
]
FEATURE_KEYS: list[str] = [f.key for f in FEATURES]
FEATURE_BY_KEY: dict[str, Feature] = {f.key: f for f in FEATURES}

_NAN = float("nan")


class TeamHistory:
    __slots__ = ("attack", "away", "competition_id", "defence", "elo", "elo_log", "home", "last_day",
                 "played", "points", "promoted", "recent", "year")

    def __init__(self) -> None:
        self.elo: float | None = None
        self.attack = self.defence = 0.0
        self.year: int | None = None
        self.competition_id: int | None = None
        self.promoted = False
        self.played = self.points = 0  # this season
        self.last_day: int | None = None
        # (day, goals for, goals against, half-time difference or None, points)
        self.recent: deque = deque(maxlen=FORM_LONG)
        self.home: deque = deque(maxlen=VENUE_WINDOW)
        self.away: deque = deque(maxlen=VENUE_WINDOW)
        self.elo_log: list[tuple[dt.date, float]] = []


class _League:
    __slots__ = ("draws", "first_year", "goals", "home_wins", "mu_away", "mu_home", "window")

    def __init__(self, year: int) -> None:
        self.first_year = year
        self.window: deque = deque(maxlen=LEAGUE_WINDOW)
        # long-run averages of European league football, replaced as matches arrive
        self.home_wins, self.draws, self.goals = 0, 0, 0
        self.mu_home, self.mu_away = math.log(1.5), math.log(1.15)

    def add(self, home_goals: int, away_goals: int) -> None:
        if len(self.window) == LEAGUE_WINDOW:
            old_home, old_away = self.window[0]
            self.home_wins -= old_home > old_away
            self.draws -= old_home == old_away
            self.goals -= old_home + old_away
        self.window.append((home_goals, away_goals))
        self.home_wins += home_goals > away_goals
        self.draws += home_goals == away_goals
        self.goals += home_goals + away_goals


def season_year(season: str) -> int:
    return int(season[:4])


class LeagueHistory:
    """Everything known about every team up to the last match added."""

    def __init__(self, params: RatingParams | None = None) -> None:
        self.params = params or RatingParams()
        self.teams: dict[int, TeamHistory] = {}
        self.leagues: dict[int, _League] = {}
        self.meetings: dict[tuple[int, int], deque] = {}
        self.last_date: dt.date | None = None
        self.matches = 0

    # ------------------------------------------------------------------ reading
    def _entry(self, team_id: int, competition_id: int, year: int) -> tuple[float, float, float, bool]:
        """Elo, attack, defence and promoted flag of a team as it starts a match in ``year``."""
        p, team = self.params, self.teams.get(team_id)
        league = self.leagues.get(competition_id)
        if team is not None and team.year == year:
            return team.elo, team.attack, team.defence, team.promoted
        promoted = league is not None and year > league.first_year and (team is None or team.year != year - 1)
        if team is None:
            return (between_seasons(None, p, promoted=promoted), p.promoted_attack if promoted else 0.0,
                    p.promoted_defence if promoted else 0.0, promoted)
        attack, defence = team.attack * p.rating_carry, team.defence * p.rating_carry
        if promoted:
            attack, defence = (attack + p.promoted_attack) / 2, (defence + p.promoted_defence) / 2
        return between_seasons(team.elo, p, promoted=promoted), attack, defence, promoted

    def _team_block(self, team_id: int, year: int, day: int | None, promoted: bool, at_home: bool) -> tuple:
        team = self.teams.get(team_id)
        # form from before a spell outside the league says little about the current side
        recent = [] if team is None or (promoted and team.year != year) else list(team.recent)
        venue = [] if not recent else list(team.home if at_home else team.away)
        n = len(recent)
        if n >= MIN_FORM_MATCHES:
            short = recent[-FORM_SHORT:]
            m = len(short)
            half = [r[3] for r in recent if r[3] is not None]
            block = (sum(r[4] for r in short) / m, sum(r[4] for r in recent) / n,
                     sum(r[1] for r in short) / m, sum(r[2] for r in short) / m,
                     sum(r[1] for r in recent) / n, sum(r[2] for r in recent) / n,
                     sum(half) / len(half) if half else _NAN, sum(r[2] == 0 for r in recent) / n)
        else:
            block = (_NAN,) * 8
        if len(venue) >= MIN_FORM_MATCHES:
            venue_block = (sum(r[4] for r in venue) / len(venue), sum(r[1] - r[2] for r in venue) / len(venue))
        else:
            venue_block = (_NAN, _NAN)
        played = team.played if team is not None and team.year == year else 0
        season_points = team.points / played if played >= MIN_FORM_MATCHES else _NAN
        if day is None:  # fixture without a date: neutral schedule
            return block, venue_block, season_points, played, float(NEUTRAL_REST_DAYS), 4.0
        rest = float(min(MAX_REST_DAYS, day - recent[-1][0])) if recent else float(MAX_REST_DAYS)
        congestion = float(sum(day - r[0] <= CONGESTION_DAYS for r in recent))
        return block, venue_block, season_points, played, rest, congestion

    def _elo_trend(self, team_id: int, elo: float, year: int) -> float:
        team = self.teams.get(team_id)
        if team is None or team.year != year or len(team.elo_log) <= FORM_LONG:
            return 0.0
        return elo - team.elo_log[-1 - FORM_LONG][1]

    def expected_goals(self, home_id: int, away_id: int, competition_id: int, year: int) -> tuple[float, float]:
        """Goals implied by the opponent-adjusted attack and defence ratings alone."""
        league = self.leagues.get(competition_id) or _League(year)
        _, home_attack, home_defence, _ = self._entry(home_id, competition_id, year)
        _, away_attack, away_defence, _ = self._entry(away_id, competition_id, year)
        return (math.exp(league.mu_home + home_attack - away_defence),
                math.exp(league.mu_away + away_attack - home_defence))

    def feature_values(self, home_id: int, away_id: int, competition_id: int, season: str,
                       date: dt.date | None) -> list[float]:
        """Values in the order of ``FEATURE_KEYS``. ``date=None`` means a fixture without a date."""
        year = season_year(season)
        day = date.toordinal() if date is not None else None
        league = self.leagues.get(competition_id) or _League(year)
        home_elo, _, _, home_new = self._entry(home_id, competition_id, year)
        away_elo, _, _, away_new = self._entry(away_id, competition_id, year)
        home_goals, away_goals = self.expected_goals(home_id, away_id, competition_id, year)
        h_block, h_venue, h_season, h_played, h_rest, h_congestion = self._team_block(home_id, year, day, home_new, True)
        a_block, a_venue, a_season, a_played, a_rest, a_congestion = self._team_block(away_id, year, day, away_new, False)

        today = day if day is not None else (self.last_date or dt.date.today()).toordinal()
        meetings = [m for m in self.meetings.get((min(home_id, away_id), max(home_id, away_id)), ())
                    if today - m[0] <= HEAD_TO_HEAD_YEARS * 365]
        h2h = sum(m[2] if m[1] == home_id else -m[2] for m in meetings) / (len(meetings) + 2)

        n = len(league.window)
        rates = (league.home_wins / n, league.draws / n, league.goals / n) if n >= 50 else (0.45, 0.25, 2.65)
        values = [home_elo - away_elo,
                  self._elo_trend(home_id, home_elo, year) - self._elo_trend(away_id, away_elo, year),
                  home_goals, away_goals]
        for home_value, away_value in zip(h_block, a_block, strict=True):
            values += (home_value, away_value)
        values += (h_venue[0], a_venue[0], h_venue[1], a_venue[1], h_season, a_season, h_rest, a_rest,
                   h_congestion, a_congestion, float(home_new), float(away_new), (h_played + a_played) / 2, h2h, *rates)
        return values

    def features_for(self, home_id: int, away_id: int, competition_id: int, season: str,
                     date: dt.date | None = None) -> dict[str, float]:
        return dict(zip(FEATURE_KEYS, self.feature_values(home_id, away_id, competition_id, season, date), strict=True))

    # ------------------------------------------------------------------ writing
    def add_match(self, competition_id: int, season: str, date: dt.date, home_id: int, away_id: int,
                  home_goals: int, away_goals: int, half_time: tuple[int, int] | None) -> None:
        p, year, day = self.params, season_year(season), date.toordinal()
        league = self.leagues.get(competition_id)
        if league is None:
            league = self.leagues[competition_id] = _League(year)
        home_expected, away_expected = self.expected_goals(home_id, away_id, competition_id, year)
        entries = [self._entry(t, competition_id, year) for t in (home_id, away_id)]
        sides = []
        for team_id, (elo, attack, defence, promoted) in zip((home_id, away_id), entries, strict=True):
            team = self.teams.get(team_id)
            if team is None:
                team = self.teams[team_id] = TeamHistory()
            if team.year != year:
                if promoted:
                    team.recent.clear(), team.home.clear(), team.away.clear()
                team.year, team.promoted, team.played, team.points = year, promoted, 0, 0
            team.elo, team.attack, team.defence, team.competition_id = elo, attack, defence, competition_id
            sides.append(team)
        home, away = sides

        change = elo_change(home.elo, away.elo, home_goals, away_goals, p)
        home.elo += change
        away.elo -= change
        # one gradient step of a Poisson model for each side's goals; goals are capped so that a
        # single freak score cannot swing a rating
        home_error = min(home_goals, 5) - home_expected
        away_error = min(away_goals, 5) - away_expected
        home.attack += p.rating_step * home_error
        away.defence -= p.rating_step * home_error
        away.attack += p.rating_step * away_error
        home.defence -= p.rating_step * away_error
        league.mu_home += 0.002 * home_error
        league.mu_away += 0.002 * away_error
        league.add(home_goals, away_goals)

        half = None if half_time is None else half_time[0] - half_time[1]
        home_points = 3 if home_goals > away_goals else 1 if home_goals == away_goals else 0
        away_points = 3 if away_goals > home_goals else 1 if home_goals == away_goals else 0
        rows = ((home, home.home, (day, home_goals, away_goals, half, home_points)),
                (away, away.away, (day, away_goals, home_goals, None if half is None else -half, away_points)))
        for team, venue, row in rows:
            team.recent.append(row)
            venue.append(row)
            team.played += 1
            team.points += row[4]
            team.last_day = day
            team.elo_log.append((date, team.elo))
        key = (min(home_id, away_id), max(home_id, away_id))
        self.meetings.setdefault(key, deque(maxlen=6)).append((day, home_id, home_goals - away_goals))
        self.last_date = date if self.last_date is None else max(date, self.last_date)
        self.matches += 1


def _rows(matches: pd.DataFrame) -> list[tuple]:
    frame = matches[REQUIRED_COLUMNS].sort_values(["date", "id"])
    dates = pd.to_datetime(frame["date"]).dt.date
    has_half = (frame["home_goals_ht"].notna() & frame["away_goals_ht"].notna()).to_numpy()
    half_home, half_away = frame["home_goals_ht"].fillna(0).astype(int), frame["away_goals_ht"].fillna(0).astype(int)
    halves = [(h, a) if ok else None for h, a, ok in zip(half_home, half_away, has_half, strict=True)]
    return list(zip(frame["id"].tolist(), frame["competition_id"].tolist(), frame["season"].tolist(), dates.tolist(),
                    frame["home_team_id"].tolist(), frame["away_team_id"].tolist(), frame["home_goals"].astype(int).tolist(),
                    frame["away_goals"].astype(int).tolist(), halves, strict=True))


def build_history(matches: pd.DataFrame, params: RatingParams | None = None) -> LeagueHistory:
    """State after every match in ``matches`` (no features): fast, used by serving."""
    history = LeagueHistory(params)
    for _, comp, season, date, home, away, hg, ag, half in _rows(matches):
        history.add_match(comp, season, date, home, away, hg, ag, half)
    return history


def build_features(matches: pd.DataFrame, params: RatingParams | None = None) -> pd.DataFrame:
    """One row of ``FEATURE_KEYS`` per match, indexed by match id."""
    history, rows = LeagueHistory(params), _rows(matches)
    ids, values, start = [], [], 0
    while start < len(rows):
        day, stop = rows[start][3], start
        while stop < len(rows) and rows[stop][3] == day:
            stop += 1
        today = rows[start:stop]
        for match_id, comp, season, date, home, away, *_ in today:
            ids.append(match_id)
            values.append(history.feature_values(home, away, comp, season, date))
        for _, comp, season, date, home, away, hg, ag, half in today:
            history.add_match(comp, season, date, home, away, hg, ag, half)
        start = stop
    return pd.DataFrame(np.array(values, dtype=float).reshape(len(ids), len(FEATURE_KEYS)),
                        index=pd.Index(ids, name="match_id"), columns=FEATURE_KEYS)


def tune_goal_ratings(matches: pd.DataFrame, params: RatingParams, last_season: str = "2021/2022") -> pd.DataFrame:
    """Grid search of the attack and defence rating settings by Poisson deviance, training seasons only."""
    from dataclasses import replace
    from itertools import product

    rows = _rows(matches[matches["season"] <= last_season])
    goals = np.array([[r[6], r[7]] for r in rows], dtype=float)
    first: dict[int, int] = {}
    counted = np.array([season_year(r[2]) > first.setdefault(r[1], season_year(r[2])) for r in rows])
    out = []
    for step, carry, level in product((0.01, 0.015, 0.02, 0.03, 0.045), (0.85, 0.95, 1.0), (-0.1, -0.2)):
        history = LeagueHistory(replace(params, rating_step=step, rating_carry=carry, promoted_attack=level,
                                        promoted_defence=level))
        expected = np.empty_like(goals)
        for i, (_, comp, season, date, home, away, hg, ag, half) in enumerate(rows):
            expected[i] = history.expected_goals(home, away, comp, season_year(season))
            history.add_match(comp, season, date, home, away, hg, ag, half)
        g, e = goals[counted], expected[counted]
        deviance = 2 * np.mean(np.where(g > 0, g * np.log(np.where(g > 0, g, 1) / e), 0) - (g - e))
        out.append({"rating_step": step, "rating_carry": carry, "promoted": level, "deviance": float(deviance)})
    return pd.DataFrame(out).sort_values("deviance").reset_index(drop=True)
