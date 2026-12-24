"""Match rating from 0 to 10: a transparent weighted formula, not a trained model.

change = sum over components of  cap * tanh(points / cap)
rating = 6.4 + 3.6 * tanh(change / 3.6)  when the change is positive
rating = 6.4 + 6.4 * tanh(change / 6.4)  when it is negative

``points`` adds up (what the player did - what is typical for the position in the same minutes) times
a fixed value per action. The cap limits what one component can add or take away, so no single stat
decides a rating, and the second step makes 0 and 10 limits that are approached, not hit. Players with under 15 minutes are not rated.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml_engine.data.events import position_group
from ml_engine.metrics_catalogue import ON_TARGET_XG_SCALE

BASE_RATING = 6.4
MIN_MINUTES = 15.0

# rating points per action
WEIGHTS: dict[str, dict[str, float]] = {
    "scoring": {"np_goals": 1.10, "penalty_goals": 0.60, "npxg": 0.40, "shots_on_target": 0.08},
    "creation": {"assists": 0.75, "xa": 0.80, "key_passes": 0.10, "passes_into_box": 0.04},
    "progression": {"progressive_passes": 0.05, "progressive_carries": 0.05, "dribbles_completed": 0.10},
    "ball_security": {"extra_completions": 0.03, "dispossessed": -0.07, "miscontrols": -0.06, "fouls_won": 0.04},
    "defending": {"tackles_won": 0.14, "interceptions": 0.12, "blocks": 0.06, "clearances": 0.04,
                  "ball_recoveries": 0.06, "pressures": 0.012, "aerial_balance": 0.05},
    "discipline": {"fouls_committed": -0.06, "yellow_cards": -0.25, "red_cards": -1.60},
    "goalkeeping": {"goals_prevented": 0.90, "saves": 0.12},
}
# largest effect of each component, by position group
CAPS: dict[str, dict[str, float]] = {
    "GK": {"scoring": 1.5, "creation": 1.0, "progression": 0.4, "ball_security": 0.6, "defending": 0.4,
           "discipline": 1.8, "goalkeeping": 2.6},
    "DF": {"scoring": 2.2, "creation": 1.6, "progression": 0.9, "ball_security": 0.8, "defending": 1.6,
           "discipline": 1.8, "goalkeeping": 0.0},
    "MF": {"scoring": 2.5, "creation": 1.8, "progression": 1.0, "ball_security": 0.8, "defending": 1.4,
           "discipline": 1.8, "goalkeeping": 0.0},
    "FW": {"scoring": 2.6, "creation": 1.8, "progression": 0.9, "ball_security": 0.7, "defending": 0.9,
           "discipline": 1.8, "goalkeeping": 0.0},
}
# typical output per 90 minutes in the four 2015/16 leagues
TYPICAL: dict[str, dict[str, float]] = {
    "GK": {"ball_recoveries": 4.69, "saves": 2.81, "progressive_passes": 3.82, "fouls_won": 0.14},
    "DF": {"np_goals": 0.034, "penalty_goals": 0.003, "npxg": 0.036, "shots_on_target": 0.13, "assists": 0.039,
           "xa": 0.039, "key_passes": 0.43, "passes_into_box": 0.62, "progressive_passes": 3.66,
           "progressive_carries": 1.16, "dribbles_completed": 0.51, "dispossessed": 0.55, "miscontrols": 0.57,
           "fouls_won": 0.88, "tackles_won": 1.16, "interceptions": 1.52, "blocks": 2.04, "clearances": 4.08,
           "ball_recoveries": 3.88, "pressures": 11.5, "aerial_balance": 0.89, "fouls_committed": 1.17,
           "yellow_cards": 0.18, "red_cards": 0.012},
    "MF": {"np_goals": 0.082, "penalty_goals": 0.011, "npxg": 0.085, "shots_on_target": 0.38, "assists": 0.096,
           "xa": 0.093, "key_passes": 1.08, "passes_into_box": 1.12, "progressive_passes": 3.80,
           "progressive_carries": 1.87, "dribbles_completed": 1.08, "dispossessed": 1.45, "miscontrols": 1.40,
           "fouls_won": 1.60, "tackles_won": 1.46, "interceptions": 1.23, "blocks": 1.95, "clearances": 1.35,
           "ball_recoveries": 5.29, "pressures": 20.0, "aerial_balance": -0.17, "fouls_committed": 1.70,
           "yellow_cards": 0.20, "red_cards": 0.009},
    "FW": {"np_goals": 0.268, "penalty_goals": 0.039, "npxg": 0.263, "shots_on_target": 0.88, "assists": 0.136,
           "xa": 0.130, "key_passes": 1.25, "passes_into_box": 1.17, "progressive_passes": 2.32,
           "progressive_carries": 3.11, "dribbles_completed": 1.40, "dispossessed": 2.23, "miscontrols": 2.84,
           "fouls_won": 1.84, "tackles_won": 0.73, "interceptions": 0.56, "blocks": 1.46, "clearances": 0.60,
           "ball_recoveries": 3.65, "pressures": 16.1, "aerial_balance": -1.27, "fouls_committed": 1.54,
           "yellow_cards": 0.14, "red_cards": 0.006},
}
PASS_ACCURACY = {"GK": 0.60, "DF": 0.787, "MF": 0.798, "FW": 0.716}


def rating_components(player_match_stats: pd.DataFrame) -> pd.DataFrame:
    """Effect of every component on the rating, after the cap. Same index as the input."""
    s = player_match_stats
    group = s["position"].map(position_group)  # the position played in this match, not the season's
    share = np.clip(s["minutes"].astype(float), 0, 100) / 90
    actions = s[[c for w in WEIGHTS.values() for c in w if c in s.columns]].astype(float).copy()
    actions["penalty_goals"] = (s["goals"] - s["np_goals"]).astype(float)
    actions["extra_completions"] = s["passes_completed"] - s["passes"] * group.map(PASS_ACCURACY)
    actions["aerial_balance"] = (s["aerials_won"] - s["aerials_lost"]).astype(float)
    actions["goals_prevented"] = s["xg_faced"] * ON_TARGET_XG_SCALE - (s["shots_on_target_faced"] - s["saves"])
    out = {}
    for component, weights in WEIGHTS.items():
        points = sum(weight * (actions[stat] - group.map(lambda g, k=stat: TYPICAL[g].get(k, 0.0)) * share)
                     for stat, weight in weights.items())
        cap = group.map(lambda g, k=component: CAPS[g][k]).astype(float)
        safe = cap.where(cap > 0, 1.0)
        out[component] = np.where(cap > 0, safe * np.tanh(points / safe), 0.0)
    return pd.DataFrame(out, index=s.index)


def match_ratings(player_match_stats: pd.DataFrame) -> pd.Series:
    """Ratings from 0 to 10, null under 15 minutes. Expects the ``player_match_stats`` columns."""
    if player_match_stats.empty:
        return pd.Series(dtype=float, index=player_match_stats.index, name="rating")
    change = rating_components(player_match_stats).sum(axis=1)
    room = np.where(change >= 0, 10 - BASE_RATING, BASE_RATING)
    rated = player_match_stats["minutes"].astype(float) >= MIN_MINUTES
    return (BASE_RATING + room * np.tanh(change / room)).round(2).where(rated).rename("rating")
