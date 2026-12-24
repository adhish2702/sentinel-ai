"""Features of the xG model: only what is known at the moment the ball is struck."""

from __future__ import annotations

import numpy as np
import pandas as pd

GOAL_X, POST_LOW, POST_HIGH = 120.0, 36.0, 44.0

SHOT_FEATURES: dict[str, tuple[str, str]] = {  # key -> (label, group)
    "distance": ("Distance to goal (yards)", "Location"),
    "angle": ("Visible goal angle (degrees)", "Location"),
    "defenders_in_cone": ("Defenders between ball and goal", "Pressure"),
    "keeper_distance": ("Distance to goalkeeper (yards)", "Pressure"),
    "under_pressure": ("Under pressure", "Pressure"),
    "one_on_one": ("One on one with the goalkeeper", "Pressure"),
    "is_header": ("Header", "Technique"),
    "is_other_body": ("Other body part", "Technique"),
    "first_time": ("First-time shot", "Technique"),
    "is_volley": ("Volley or overhead kick", "Technique"),
    "is_lob": ("Lob", "Technique"),
    "assisted": ("Shot from a team-mate's pass", "Build-up"),
    "is_penalty": ("Penalty", "Situation"),
    "is_free_kick": ("Direct free kick", "Situation"),
    "from_counter": ("Counter-attack", "Situation"),
    "from_corner": ("After a corner", "Situation"),
    "from_free_kick": ("After a free kick", "Situation"),
}
SHOT_FEATURE_KEYS = list(SHOT_FEATURES)
# never inputs: the outcome, the goal flag and StatsBomb's own xG
FORBIDDEN_COLUMNS = ("xg", "is_goal", "outcome")


def goal_angle(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Angle in degrees between the two posts as seen from the ball."""
    depth = np.maximum(GOAL_X - x, 0.01)
    return np.degrees(np.abs(np.arctan2(POST_HIGH - y, depth) - np.arctan2(POST_LOW - y, depth)))


def shot_features(shots: pd.DataFrame) -> pd.DataFrame:
    x, y = shots["x"].to_numpy(float), shots["y"].to_numpy(float)
    flag = lambda condition: condition.astype(float)  # noqa: E731
    return pd.DataFrame({
        "distance": np.hypot(GOAL_X - x, 40.0 - y),
        "angle": goal_angle(x, y),
        "defenders_in_cone": pd.to_numeric(shots["defenders_in_cone"]).astype(float),
        "keeper_distance": pd.to_numeric(shots["keeper_distance"]).astype(float),
        "under_pressure": flag(shots["under_pressure"]),
        "one_on_one": flag(shots["one_on_one"]),
        "is_header": flag(shots["body_part"] == "Head"),
        "is_other_body": flag(shots["body_part"] == "Other"),
        "first_time": flag(shots["first_time"]),
        "is_volley": flag(shots["technique"].isin(["Volley", "Half Volley", "Overhead Kick"])),
        "is_lob": flag(shots["technique"] == "Lob"),
        "assisted": flag(shots["assist_player_id"].notna()),
        "is_penalty": flag(shots["shot_type"] == "Penalty"),
        "is_free_kick": flag(shots["shot_type"] == "Free Kick"),
        "from_counter": flag(shots["play_pattern"] == "From Counter"),
        "from_corner": flag(shots["play_pattern"] == "From Corner"),
        "from_free_kick": flag(shots["play_pattern"] == "From Free Kick"),
    }, index=shots.index)[SHOT_FEATURE_KEYS]
