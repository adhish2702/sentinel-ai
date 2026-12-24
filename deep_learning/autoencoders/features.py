"""Per-90 features of one player appearance, standardised within the position group."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml_engine.data.events import position_group

GROUPS = ("GK", "DF", "MF", "FW")
GROUP_NAMES = {"GK": "goalkeepers", "DF": "defenders", "MF": "midfielders", "FW": "forwards"}
MIN_MINUTES = 45.0  # per-90 rates from shorter spells are mostly noise


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    good: int  # 1 more is better, -1 more is worse, 0 neutral volume or style


OUTFIELD: tuple[Feature, ...] = (
    Feature("goals", "Goals", 1), Feature("assists", "Assists", 1), Feature("shots", "Shots", 1), Feature("xg", "Expected goals", 1),
    Feature("key_passes", "Key passes", 1), Feature("xa", "Expected assists", 1), Feature("touches_in_box", "Touches in the box", 1),
    Feature("passes", "Passes", 0), Feature("progressive_passes", "Progressive passes", 1),
    Feature("passes_into_box", "Passes into the box", 1), Feature("crosses", "Crosses", 0), Feature("long_balls", "Long balls", 0),
    Feature("carries", "Carries", 0), Feature("progressive_carries", "Progressive carries", 1),
    Feature("carry_distance", "Carry distance (yards)", 0), Feature("dribbles", "Dribbles attempted", 0),
    Feature("tackles", "Tackles", 0), Feature("interceptions", "Interceptions", 0), Feature("blocks", "Blocks", 0),
    Feature("clearances", "Clearances", 0), Feature("pressures", "Pressures", 0), Feature("ball_recoveries", "Ball recoveries", 1),
    Feature("aerials_won", "Aerial duels won", 1), Feature("aerials_lost", "Aerial duels lost", -1),
    Feature("fouls_committed", "Fouls committed", -1), Feature("fouls_won", "Fouls won", 0),
    Feature("dispossessed", "Times dispossessed", -1), Feature("miscontrols", "Miscontrols", -1),
)
KEEPER: tuple[Feature, ...] = (
    Feature("saves", "Saves", 1), Feature("goals_conceded", "Goals conceded", -1), Feature("xg_faced", "Expected goals faced", 0),
)
_KEEPER_SHARED = ("passes", "long_balls", "carry_distance", "clearances", "ball_recoveries")
FEATURES: tuple[Feature, ...] = OUTFIELD + KEEPER
KEYS = [f.key for f in FEATURES]


def active_mask(group: str) -> np.ndarray:
    """Features that mean something for a position group. The rest are ignored in input and error."""
    keeper = {f.key for f in KEEPER} | set(_KEEPER_SHARED)
    outfield = {f.key for f in OUTFIELD}
    return np.array([key in (keeper if group == "GK" else outfield) for key in KEYS])


ACTIVE = np.stack([active_mask(g) for g in GROUPS])


def group_index(frame: pd.DataFrame) -> np.ndarray:
    names = frame["position_group"] if "position_group" in frame else frame["position"].map(position_group)
    return np.array([GROUPS.index(g) for g in names], dtype=int)


def per_90(frame: pd.DataFrame) -> np.ndarray:
    minutes = frame["minutes"].to_numpy(dtype=float)
    return frame[KEYS].to_numpy(dtype=float) * (90.0 / np.maximum(minutes, 1.0))[:, None]


@dataclass
class GroupScaler:
    """Mean and spread of square-rooted rates per position group, learned on training players.

    Counts such as shots are skewed. The square root makes their spread similar at low and high levels.
    """

    mean: np.ndarray  # (groups, features) of sqrt(rate)
    std: np.ndarray
    typical: np.ndarray  # (groups, features) plain mean rate, for explanations

    @classmethod
    def fit(cls, rates: np.ndarray, groups: np.ndarray) -> GroupScaler:
        roots = np.sqrt(np.maximum(rates, 0))
        mean, std, typical = (np.zeros((len(GROUPS), len(KEYS))) for _ in range(3))
        for g in range(len(GROUPS)):
            mine = groups == g
            if not mine.any():
                raise ValueError(f"No training rows for position group {GROUPS[g]}.")
            mean[g], std[g], typical[g] = roots[mine].mean(axis=0), roots[mine].std(axis=0), rates[mine].mean(axis=0)
        return cls(mean, np.maximum(std, 0.1), typical)

    def transform(self, rates: np.ndarray, groups: np.ndarray) -> np.ndarray:
        z = (np.sqrt(np.maximum(rates, 0)) - self.mean[groups]) / self.std[groups]
        return np.where(ACTIVE[groups], z, 0.0).astype(np.float32)

    def to_dict(self) -> dict:
        return {name: [[float(v) for v in row] for row in getattr(self, name)] for name in self.__dataclass_fields__}

    @classmethod
    def from_dict(cls, values: dict) -> GroupScaler:
        return cls(**{k: np.array(v) for k, v in values.items()})
