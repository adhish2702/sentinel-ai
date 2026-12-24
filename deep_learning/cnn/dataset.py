"""Touch-map examples for the role model: classes, augmentation and player-grouped folds."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

ROLES = ("Goalkeeper", "Centre back", "Full back", "Defensive midfield", "Central midfield", "Attacking midfield",
         "Winger", "Striker")
GRID = (12, 8)
MIN_MINUTES = 450.0  # five full matches: enough touches for a stable map


def role_of(position: str) -> int:
    """Index in ``ROLES`` for a StatsBomb position name."""
    if position == "Goalkeeper":
        return 0
    if "Center Back" in position:
        return 1
    if "Back" in position:  # full backs and wing backs
        return 2
    if "Defensive Midfield" in position:
        return 3
    if "Attacking Midfield" in position:
        return 5
    if position in {"Left Midfield", "Right Midfield"} or "Wing" in position:
        return 6
    if "Center Midfield" in position:
        return 4
    if "Forward" in position or "Striker" in position:
        return 7
    raise ValueError(f"Unknown position '{position}'")


def parse_grid(value) -> np.ndarray | None:
    """Touch grid from JSON text or nested lists, normalised to sum to 1. None when there are no touches."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    grid = np.array(json.loads(value) if isinstance(value, str) else value, dtype=np.float64)
    if grid.shape != GRID or not np.isfinite(grid).all() or (grid < 0).any():
        raise ValueError(f"A touch grid must be {GRID[0]} x {GRID[1]} non-negative numbers, got shape {grid.shape}.")
    return grid / grid.sum() if grid.sum() > 0 else None


def eligible(season_stats: pd.DataFrame, min_minutes: float = MIN_MINUTES) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """``(rows, grids, role index)`` for seasons with enough minutes and a touch map."""
    frame = season_stats[season_stats["minutes"] >= min_minutes].copy()
    grids = [parse_grid(v) for v in frame["touch_grid"]]
    known = np.array([g is not None for g in grids], dtype=bool)
    frame = frame[known].reset_index(drop=True)
    return frame, np.stack([g for g in grids if g is not None]), np.array([role_of(p) for p in frame["position"]])


def features(grids: np.ndarray) -> np.ndarray:
    """Square roots tame the few very busy cells. Scaled so that an even spread of touches gives 1."""
    return np.sqrt(np.asarray(grids, dtype=np.float64) * GRID[0] * GRID[1]).astype(np.float32)


def augment(grids: np.ndarray, touches: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """New versions of season maps.

    * Left and right are swapped at random: a left back and a right back have the same role.
    * Touches are redrawn from the map with a random share of the season's count, which is what the map
      of a shorter spell of the same player would look like.
    """
    out = np.empty_like(grids)
    counts = np.maximum(60, (touches * rng.uniform(0.15, 1.0, len(grids)))).astype(int)
    for i, (grid, count) in enumerate(zip(grids, counts, strict=True)):
        drawn = rng.multinomial(count, grid.ravel() / grid.sum()).reshape(GRID) / count
        out[i] = drawn[:, ::-1] if rng.random() < 0.5 else drawn
    return out


def player_folds(roles: np.ndarray, players: np.ndarray, folds: int = 5, seed: int = 0) -> np.ndarray:
    """Fold number per row. All seasons of a player share a fold, and roles are balanced over folds."""
    out = np.empty(len(roles), dtype=int)
    splitter = StratifiedGroupKFold(n_splits=folds, shuffle=True, random_state=seed)
    for number, (_, held_out) in enumerate(splitter.split(np.zeros(len(roles)), roles, groups=players)):
        out[held_out] = number
    return out
