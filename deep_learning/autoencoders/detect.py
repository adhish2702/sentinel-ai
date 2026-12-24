"""Score player appearances with the active autoencoder and store the strongest outliers.

A high score means the numbers of a match fit together in a way that is rare for the position. It says
nothing about the reason, and in particular nothing about conduct.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from sqlalchemy import delete, text

from deep_learning.autoencoders.features import (
    ACTIVE,
    FEATURES,
    GROUP_NAMES,
    GROUPS,
    KEYS,
    MIN_MINUTES,
    GroupScaler,
    group_index,
    per_90,
)
from deep_learning.autoencoders.model import PlayerAutoencoder
from deep_learning.autoencoders.train import band_of, rebuild, row_errors
from deep_learning.common import load_artifact
from shared.db import get_engine, session_scope
from shared.db.models import Anomaly
from shared.registry import load_active

log = logging.getLogger("sentinel.dl.autoencoder")
NAME = "player_autoencoder"
METHOD = "autoencoder"
MAX_STORED = 300
MAX_DRIVERS = 4


class LoadedAutoencoder:
    def __init__(self, payload: dict) -> None:
        if payload["features"] != KEYS:
            raise RuntimeError("The stored autoencoder was trained with other features. Train it again.")
        self.scaler = GroupScaler.from_dict(payload["scaler"])
        self.quantiles = np.array(payload["quantiles"])
        self.model = PlayerAutoencoder(**payload["config"])
        self.model.load_state_dict(payload["state_dict"])
        self.model.eval()

    def rank(self, errors: np.ndarray, bands: np.ndarray) -> np.ndarray:
        """Share of comparable appearances with a smaller error."""
        levels = np.linspace(0, 1, self.quantiles.shape[1])
        return np.array([np.interp(e, self.quantiles[b], levels) for e, b in zip(errors, bands, strict=True)])


def load(path) -> LoadedAutoencoder:
    return LoadedAutoencoder(load_artifact(path))


def _drivers(rates: np.ndarray, z: np.ndarray, residual: np.ndarray, group: int, typical: np.ndarray) -> list[dict]:
    """The features the network failed to rebuild, most unusual first."""
    # a feature explains the outlier when it is itself far from normal, in the direction the network missed
    order = np.argsort(-np.abs(residual) * ACTIVE[group])
    clear = [i for i in order if ACTIVE[group][i] and abs(z[i]) >= 1.5 and residual[i] * z[i] > 0]
    chosen = (clear or [i for i in np.argsort(-np.abs(z)) if ACTIVE[group][i]])[:MAX_DRIVERS]
    return [{"feature": KEYS[i], "label": f"{FEATURES[i].label} per 90", "value": round(float(rates[i]), 2),
             "typical": round(float(typical[group, i]), 2), "z": round(float(z[i]), 2)} for i in chosen]


def _score(frame: pd.DataFrame, model: LoadedAutoencoder) -> pd.DataFrame:
    out = pd.DataFrame({"score": np.nan, "drivers": [[] for _ in range(len(frame))], "error": np.nan}, index=frame.index)
    enough = (frame["minutes"] >= MIN_MINUTES).to_numpy()
    if not enough.any():
        return out
    part = frame[enough]
    rates, groups = per_90(part), group_index(part)
    z = model.scaler.transform(rates, groups)
    rebuilt = rebuild(model.model, z, groups)
    errors = row_errors(z, rebuilt, groups)
    out.loc[enough, "error"] = errors
    out.loc[enough, "score"] = model.rank(errors, band_of(groups, part["minutes"].to_numpy(dtype=float))).round(5)
    drivers = pd.Series([_drivers(rates[i], z[i], z[i] - rebuilt[i], groups[i], model.scaler.typical) for i in range(len(part))],
                        index=part.index, dtype=object)
    out.loc[enough, "drivers"] = drivers
    return out


def score_player_matches(frame: pd.DataFrame) -> pd.DataFrame:
    """``score`` (0-1) and ``drivers`` for rows shaped like ``player_match_stats``, on the same index.

    The score is the share of comparable appearances (position group, part or full match) that are less
    unusual. Appearances under 45 minutes get no score, because their per-90 rates are mostly noise.
    """
    _, model = load_active(NAME, load)
    return _score(frame, model)[["score", "drivers"]]


def direction_of(drivers: list[dict], row: pd.Series) -> str:
    if row["passes"] == 0 and row["touches"] == 0:
        return "data_quality"  # nobody plays 45 minutes without touching the ball
    good = {f.key: f.good for f in FEATURES}
    signed = [good[d["feature"]] * float(np.clip(d["z"], -4, 4)) for d in drivers]
    total = sum(signed)
    weight = sum(abs(d["z"]) for d in drivers) or 1.0
    if total > 0.5 * weight:
        return "exceptional"
    if total < -0.5 * weight:
        return "poor"
    return "unusual_profile"


def _summary(name: str, group: str, row: pd.Series, drivers: list[dict], direction: str) -> str:
    if direction == "data_quality":
        return (f"{name} is credited with {row['minutes']:.0f} minutes but no touches. This points to a gap in the recorded events, "
                "not to the player.")
    parts = [f"{d['label'][0].lower()}{d['label'][1:]} {d['value']:g} (typical for {GROUP_NAMES[group]}: {d['typical']:g})"
             for d in drivers[:3]]
    lead = {"exceptional": "far more productive than usual", "poor": "well below usual levels",
            "unusual_profile": "an unusual mix of actions"}[direction]
    sentence = "; ".join(parts)
    return f"{name}, {row['minutes']:.0f} minutes: {lead}. " + sentence[0].upper() + sentence[1:] + ". Statistical outlier only."


def load_appearances() -> pd.DataFrame:
    columns = ", ".join(f"s.{c}" for c in dict.fromkeys(["player_id", "match_id", "position", "minutes", "touches", *KEYS]))
    query = f"select {columns}, p.short_name from player_match_stats s join players p on p.id = s.player_id"  # noqa: S608
    with get_engine().connect() as connection:
        return pd.read_sql(text(query), connection)


def run(limit: int = MAX_STORED) -> int:
    """Replace the stored autoencoder anomalies with the ``limit`` most unusual appearances. Safe to rerun."""
    version, model = load_active(NAME, load)
    frame = load_appearances()
    scored = _score(frame, model)
    top = scored.dropna(subset=["score"]).sort_values(["score", "error"], ascending=False).head(limit)
    groups = group_index(frame.loc[top.index]) if len(top) else []
    rows = []
    for (index, item), group in zip(top.iterrows(), groups, strict=True):
        row = frame.loc[index]
        direction = direction_of(item["drivers"], row)
        rows.append(Anomaly(entity_kind="player_match", player_id=int(row["player_id"]), match_id=int(row["match_id"]), method=METHOD,
                            score=float(item["score"]), direction=direction, drivers=item["drivers"],
                            summary=_summary(row["short_name"], GROUPS[group], row, item["drivers"], direction),
                            model_version=version.version))
    with session_scope() as session:
        session.execute(delete(Anomaly).where(Anomaly.method == METHOD))
        session.add_all(rows)
    log.info("Stored %d autoencoder anomalies.", len(rows))
    return len(rows)
