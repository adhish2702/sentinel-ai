"""Serve the active role network and store its output on player profiles."""

from __future__ import annotations

import logging

import numpy as np
import torch
from sqlalchemy import select

from deep_learning.cnn.dataset import ROLES, features, parse_grid
from deep_learning.cnn.model import RoleCNN, mirrored_probabilities
from deep_learning.common import load_artifact
from shared.db import session_scope
from shared.db.models import PlayerProfile, PlayerSeasonStats
from shared.registry import load_active

log = logging.getLogger("sentinel.dl.roles")
NAME = "role_cnn"


class LoadedRoleModel:
    def __init__(self, payload: dict) -> None:
        self.roles: list[str] = payload["roles"]
        self.min_minutes: float = payload["config"]["min_minutes"]
        self.fold_of_player: dict[int, int] = payload["fold_of_player"]
        self.models = []
        for state in payload["state_dicts"]:
            model = RoleCNN(payload["config"]["width"], payload["config"]["dropout"])
            model.load_state_dict(state)
            self.models.append(model.eval())

    def per_fold(self, grids: np.ndarray) -> np.ndarray:
        """(folds, n, roles)"""
        maps = torch.from_numpy(features(grids))
        with torch.inference_mode():
            return np.stack([mirrored_probabilities(m, maps).double().numpy() for m in self.models])


def load(path) -> LoadedRoleModel:
    return LoadedRoleModel(load_artifact(path))


def _as_dicts(probabilities: np.ndarray, roles: list[str]) -> list[dict[str, float]]:
    out = []
    for row in probabilities:
        rounded = np.round(row / row.sum(), 4)
        rounded[rounded.argmax()] += 1.0 - rounded.sum()  # rounding must not break the sum
        out.append({role: round(float(p), 4) for role, p in zip(roles, rounded, strict=True)})
    return out


def role_probabilities(touch_grids: np.ndarray) -> list[dict[str, float]]:
    """One ``{role: probability}`` per 12 x 8 touch map (any non-negative scale), averaged over all networks."""
    grids = np.asarray(touch_grids, dtype=float)
    if grids.ndim != 3:
        raise ValueError("Expected touch grids of shape (n, 12, 8).")
    parsed = [parse_grid(g) for g in grids]
    if any(g is None for g in parsed):
        raise ValueError("A touch grid without touches has no role.")
    if not parsed:
        return []
    _, model = load_active(NAME, load)
    return _as_dicts(model.per_fold(np.stack(parsed)).mean(axis=0), model.roles)


def write_role_probabilities() -> int:
    """Fill ``player_profiles.role_probabilities``. Safe to rerun; only touches rows that already exist.

    Players from the training data are scored by the network that did not see them.
    """
    _, model = load_active(NAME, load)
    with session_scope() as session:
        rows = session.execute(
            select(PlayerProfile, PlayerSeasonStats.player_id, PlayerSeasonStats.touch_grid)
            .join(PlayerSeasonStats, PlayerSeasonStats.id == PlayerProfile.season_stats_id)
            .where(PlayerSeasonStats.minutes >= model.min_minutes).order_by(PlayerProfile.season_stats_id)).all()
        usable = [(profile, player, parse_grid(grid)) for profile, player, grid in rows]
        usable = [row for row in usable if row[2] is not None]
        if not usable:
            log.warning("No player profiles to update. Train the player models first, then call write_role_probabilities().")
            return 0
        folds = model.per_fold(np.stack([grid for *_, grid in usable]))
        chosen = np.stack([folds[model.fold_of_player[player], i] if player in model.fold_of_player else folds[:, i].mean(axis=0)
                           for i, (_, player, _) in enumerate(usable)])
        for (profile, *_), values in zip(usable, _as_dicts(chosen, model.roles), strict=True):
            profile.role_probabilities = values
    log.info("Role probabilities written for %d player seasons.", len(usable))
    return len(usable)


__all__ = ["ROLES", "role_probabilities", "write_role_probabilities"]
