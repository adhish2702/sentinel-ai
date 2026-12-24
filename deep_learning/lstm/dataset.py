"""Per-team match sequences for the form model.

History is walked one day at a time. All fixtures of a day are described before any of their results are
added, so a sequence holds only matches played before the day of the fixture. Training and serving use the
same ``FormHistory`` object and therefore the same features.
"""

from __future__ import annotations

import datetime as dt
from collections import deque
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml_engine.evaluation.metrics import RESULT_CODES
from ml_engine.feature_engineering.elo import BASE, RatingParams, between_seasons, elo_change

TRAIN_UNTIL = "2021/2022"
VALIDATION_UNTIL = "2023/2024"  # later seasons are the untouched test period

MAX_SEQUENCE = 20
REST_CAP = 30.0
NEUTRAL_REST = 7.0  # for a fixture whose date is not known

STEP_FEATURES = ("goals_for", "goals_against", "half_time_for", "half_time_against", "half_time_known", "win", "draw",
                 "home", "rest_days", "opponent_elo", "own_elo", "days_ago", "present")
CONTEXT_FEATURES = ("home_elo", "away_elo", "elo_gap", "home_rest", "away_rest", "home_history", "away_history")
COLUMNS = ["id", "competition_id", "season", "date", "home_team_id", "away_team_id", "home_goals", "away_goals",
           "home_goals_ht", "away_goals_ht", "result"]


@dataclass
class _Team:
    elo: float = BASE
    season: int | None = None
    recent: deque | None = None  # (day, step values without days_ago and present)


class FormHistory:
    """State of every team after the last match added."""

    def __init__(self, params: RatingParams | None = None) -> None:
        self.params = params or RatingParams()
        self.teams: dict[int, _Team] = {}
        self.first_season: dict[int, int] = {}
        self.league_of: dict[int, int] = {}
        self.last_day: int | None = None

    def _entry(self, team_id: int, competition_id: int, year: int) -> tuple[float, bool]:
        """Elo with which a team starts a match in ``year``, and whether it is new to the league."""
        team = self.teams.get(team_id)
        if team is not None and team.season == year:
            return team.elo, False
        opened = self.first_season.get(competition_id)
        promoted = opened is not None and year > opened and (team is None or team.season != year - 1)
        return between_seasons(team.elo if team else None, self.params, promoted=promoted), promoted

    def _sequence(self, team_id: int, day: int, fresh: bool) -> tuple[np.ndarray, int, float]:
        out = np.zeros((MAX_SEQUENCE, len(STEP_FEATURES)), dtype=np.float32)
        team = self.teams.get(team_id)
        # results from before a spell outside the league say little about the current side
        recent = [] if team is None or fresh else [r for r in team.recent if r[0] < day]
        for row, (played, values) in zip(range(MAX_SEQUENCE - len(recent), MAX_SEQUENCE), recent, strict=True):
            out[row] = (*values, min(400.0, day - played), 1.0)
        rest = min(REST_CAP, day - recent[-1][0]) if recent else REST_CAP
        return out, len(recent), rest

    def describe(self, home_id: int, away_id: int, competition_id: int, season: str, date: dt.date | None):
        """``(home sequence, away sequence, context)``, unscaled. ``date=None`` means a neutral next fixture."""
        year = int(season[:4])
        day = date.toordinal() if date else (self.last_day or dt.date.today().toordinal()) + 1
        home_elo, home_new = self._entry(home_id, competition_id, year)
        away_elo, away_new = self._entry(away_id, competition_id, year)
        home, home_n, home_rest = self._sequence(home_id, day, home_new)
        away, away_n, away_rest = self._sequence(away_id, day, away_new)
        if date is None:
            home_rest = away_rest = NEUTRAL_REST
        context = np.array([home_elo, away_elo, home_elo - away_elo, home_rest, away_rest, home_n, away_n], dtype=np.float32)
        return home, away, context

    def add(self, competition_id: int, season: str, date: dt.date, home_id: int, away_id: int, home_goals: int,
            away_goals: int, half: tuple[float, float] | None) -> None:
        year, day = int(season[:4]), date.toordinal()
        self.first_season.setdefault(competition_id, year)
        (home_elo, home_new), (away_elo, away_new) = (self._entry(t, competition_id, year) for t in (home_id, away_id))
        change = elo_change(home_elo, away_elo, home_goals, away_goals, self.params)
        half_home, half_away, known = (*half, 1.0) if half else (0.0, 0.0, 0.0)
        sides = ((home_id, home_new, home_elo, away_elo, home_goals, away_goals, half_home, half_away, 1.0, change),
                 (away_id, away_new, away_elo, home_elo, away_goals, home_goals, half_away, half_home, 0.0, -change))
        for team_id, fresh, elo, other, scored, conceded, half_for, half_against, at_home, delta in sides:
            team = self.teams.setdefault(team_id, _Team())
            if team.recent is None or fresh:
                team.recent = deque(maxlen=MAX_SEQUENCE)
            rest = min(REST_CAP, day - team.recent[-1][0]) if team.recent else REST_CAP
            team.recent.append((day, (scored, conceded, half_for, half_against, known, float(scored > conceded),
                                      float(scored == conceded), at_home, rest, other, elo)))
            team.elo, team.season = elo + delta, year
            self.league_of[team_id] = competition_id
        self.last_day = max(day, self.last_day or day)


@dataclass
class SequenceData:
    match_id: np.ndarray
    season: np.ndarray
    competition: np.ndarray
    home: np.ndarray  # (n, MAX_SEQUENCE, steps)
    away: np.ndarray
    context: np.ndarray
    y: np.ndarray  # 0 home win, 1 draw, 2 away win

    def __len__(self) -> int:
        return len(self.y)

    def part(self, mask: np.ndarray) -> SequenceData:
        return SequenceData(*(getattr(self, name)[mask] for name in self.__dataclass_fields__))


def _rows(matches: pd.DataFrame) -> list[tuple]:
    frame = matches[COLUMNS].sort_values(["date", "id"])
    dates = pd.to_datetime(frame["date"]).dt.date
    return list(zip(frame["id"].tolist(), frame["competition_id"].tolist(), frame["season"].tolist(), dates.tolist(),
                    frame["home_team_id"].tolist(), frame["away_team_id"].tolist(), frame["home_goals"].astype(int).tolist(),
                    frame["away_goals"].astype(int).tolist(), frame["home_goals_ht"].tolist(),
                    frame["away_goals_ht"].tolist(), frame["result"].map(RESULT_CODES).tolist(), strict=True))


def _add(history: FormHistory, row: tuple) -> None:
    _, competition, season, date, home, away, home_goals, away_goals, half_home, half_away, _ = row
    half = None if pd.isna(half_home) or pd.isna(half_away) else (half_home, half_away)
    history.add(competition, season, date, home, away, home_goals, away_goals, half)


def build_history(matches: pd.DataFrame) -> FormHistory:
    history = FormHistory()
    for row in _rows(matches):
        _add(history, row)
    return history


def build_sequences(matches: pd.DataFrame) -> SequenceData:
    history, rows, out, start = FormHistory(), _rows(matches), [], 0
    while start < len(rows):
        stop = start
        while stop < len(rows) and rows[stop][3] == rows[start][3]:
            stop += 1
        for match_id, competition, season, date, home, away, *_, result in rows[start:stop]:
            out.append((match_id, season, competition, *history.describe(home, away, competition, season, date), result))
        for row in rows[start:stop]:
            _add(history, row)
        start = stop
    columns = list(zip(*out, strict=True))
    return SequenceData(np.array(columns[0]), np.array(columns[1]), np.array(columns[2]), np.stack(columns[3]),
                        np.stack(columns[4]), np.stack(columns[5]), np.array(columns[6], dtype=np.int64))


def split_masks(season: np.ndarray) -> dict[str, np.ndarray]:
    return {"train": season <= TRAIN_UNTIL, "validation": (season > TRAIN_UNTIL) & (season <= VALIDATION_UNTIL),
            "test": season > VALIDATION_UNTIL}


@dataclass
class Scaler:
    """Standardisation learned on training matches. Padding steps stay exactly zero."""

    step_mean: np.ndarray
    step_std: np.ndarray
    context_mean: np.ndarray
    context_std: np.ndarray

    @classmethod
    def fit(cls, data: SequenceData) -> Scaler:
        steps = np.concatenate([data.home, data.away]).reshape(-1, len(STEP_FEATURES))
        steps = steps[steps[:, -1] > 0]
        mean, std = steps.mean(axis=0), steps.std(axis=0)
        for i, name in enumerate(STEP_FEATURES):
            if name in {"half_time_known", "win", "draw", "home", "present"}:
                mean[i], std[i] = 0.0, 1.0
        return cls(mean, np.maximum(std, 1e-6), data.context.mean(axis=0), np.maximum(data.context.std(axis=0), 1e-6))

    def steps(self, values: np.ndarray) -> np.ndarray:
        return ((values - self.step_mean) / self.step_std * values[..., -1:]).astype(np.float32)

    def context(self, values: np.ndarray) -> np.ndarray:
        return ((values - self.context_mean) / self.context_std).astype(np.float32)

    def to_dict(self) -> dict:
        return {name: [float(v) for v in getattr(self, name)] for name in self.__dataclass_fields__}

    @classmethod
    def from_dict(cls, values: dict) -> Scaler:
        return cls(**{name: np.array(v, dtype=np.float32) for name, v in values.items()})
