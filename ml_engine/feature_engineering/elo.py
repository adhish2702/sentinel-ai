"""Team strength ratings: Elo with home advantage, goal margin and season carry-over.

Ratings are kept per league. The five leagues never meet in this data, so ratings are comparable
within a league only, and every league is centred on 1500.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd

BASE = 1500.0


@dataclass(frozen=True)
class RatingParams:
    """Tuned with ``tune`` and ``match_features.tune_goal_ratings`` on seasons up to 2021/22 only."""

    k: float = 16.0
    home_advantage: float = 60.0
    season_carry: float = 0.95  # share of the distance from the mean kept over the summer
    promoted_level: float = 1420.0  # starting point of a team that was not in the league last season
    # online Poisson attack and defence ratings, on the log-goals scale
    rating_step: float = 0.015
    rating_carry: float = 0.95
    promoted_attack: float = -0.2
    promoted_defence: float = -0.2


def expected_score(rating_gap: float) -> float:
    """Expected share of the points (win 1, draw 0.5) for a side rated ``rating_gap`` higher."""
    return 1.0 / (1.0 + 10.0 ** (-rating_gap / 400.0))


def margin_multiplier(goal_difference: int, winner_gap: float) -> float:
    """Bigger wins move ratings more, damped when the favourite wins big so ratings do not inflate."""
    if goal_difference == 0:
        return 1.0
    return math.log(abs(goal_difference) + 1.0) * 2.2 / (winner_gap * 0.001 + 2.2)


def elo_change(home_elo: float, away_elo: float, home_goals: int, away_goals: int, params: RatingParams) -> float:
    """Points gained by the home side (and lost by the away side)."""
    gap = home_elo + params.home_advantage - away_elo
    difference = home_goals - away_goals
    score = 1.0 if difference > 0 else 0.5 if difference == 0 else 0.0
    winner_gap = gap if difference >= 0 else -gap
    return params.k * margin_multiplier(difference, winner_gap) * (score - expected_score(gap))


def between_seasons(rating: float | None, params: RatingParams, *, promoted: bool) -> float:
    """Rating at the start of a new season: pulled towards the mean, or towards the promoted level."""
    if rating is None:
        return params.promoted_level if promoted else BASE
    carried = BASE + params.season_carry * (rating - BASE)
    return (carried + params.promoted_level) / 2 if promoted else carried


def tune(matches: pd.DataFrame, last_season: str = "2021/2022", burn_in_seasons: int = 1) -> pd.DataFrame:
    """Grid search of the Elo parameters by the squared error of the expected score.

    Only seasons up to ``last_season`` are read, so validation and test seasons play no part.
    """
    frame = matches[matches["season"] <= last_season].sort_values(["date", "id"])
    first = frame.groupby("competition_id")["season"].transform("min").str[:4].astype(int)
    counted = (frame["season"].str[:4].astype(int) - first >= burn_in_seasons).to_numpy()
    rows = list(zip(frame["competition_id"], frame["season"].str[:4].astype(int), frame["home_team_id"],
                    frame["away_team_id"], frame["home_goals"], frame["away_goals"], strict=True))
    difference = np.array([r[4] - r[5] for r in rows])
    actual = np.where(difference > 0, 1.0, np.where(difference == 0, 0.5, 0.0))
    out = []
    for k, home, carry, promoted in product((12, 16, 20, 25), (45, 60, 75), (0.9, 0.95, 1.0), (1400, 1420, 1440)):
        params = RatingParams(k=k, home_advantage=home, season_carry=carry, promoted_level=promoted)
        ratings: dict[int, tuple[float, int]] = {}
        opened: dict[int, int] = {}
        expected = np.empty(len(rows))
        for i, (comp, year, h, a, hg, ag) in enumerate(rows):
            opened.setdefault(comp, year)
            now = []
            for team in (h, a):
                rating, last = ratings.get(team, (None, None))
                if last != year:
                    rating = between_seasons(rating, params, promoted=year > opened[comp] and last != year - 1)
                now.append(rating)
            expected[i] = expected_score(now[0] + home - now[1])
            change = elo_change(now[0], now[1], hg, ag, params)
            ratings[h], ratings[a] = (now[0] + change, year), (now[1] - change, year)
        error = float(np.mean((expected[counted] - actual[counted]) ** 2))
        out.append({"k": k, "home_advantage": home, "season_carry": carry, "promoted_level": promoted, "mse": error})
    return pd.DataFrame(out).sort_values("mse").reset_index(drop=True)


def elo_history(team_id: int) -> list[dict]:
    """Rating of a team after each of its matches, oldest first: ``[{date, elo}]``."""
    from ml_engine.feature_engineering.state import current_state

    team = current_state().history.teams.get(int(team_id))
    return [{"date": day, "elo": round(value, 1)} for day, value in team.elo_log] if team else []
