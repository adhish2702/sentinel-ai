"""Fit player styles, score every player with enough minutes and rebuild ``player_profiles``."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from sqlalchemy import delete, insert

from ml_engine.metrics_catalogue import METRIC_KEYS, metric_frame
from recommendation_engine.config import (
    COMPONENTS,
    EXPOSURE_WEIGHTS,
    MIN_MINUTES,
    ROLE_WEIGHTS,
)
from recommendation_engine.scoring import (
    hidden_value,
    hidden_value_reasons,
    percentile_frame,
    performance,
    team_strength,
)
from recommendation_engine.styles import add_style_features, assign, fit_styles
from shared.config import get_settings
from shared.db import session_scope
from shared.db.models import PlayerProfile
from shared.registry import ModelNotTrained, new_version, register
from shared.tracking import tracked_run

log = logging.getLogger("sentinel.train.players")


def build_profiles(season_stats: pd.DataFrame, matches: pd.DataFrame) -> tuple[dict, dict, pd.DataFrame]:
    """Return ``(style bundle, report, profiles)`` with one profile per player above the threshold."""
    frame = add_style_features(metric_frame(season_stats))
    bundle, report = fit_styles(frame)
    percentiles = percentile_frame(frame)
    players = frame[frame["minutes"] >= MIN_MINUTES]
    score, components = performance(players, percentiles.loc[players.index])
    hidden = hidden_value(frame, percentiles, team_strength(matches))
    styles = assign(bundle, players)
    profiles = styles.assign(performance_score=score.round(1), hidden_value_index=hidden["index"])
    profiles["score_components"] = [_clean(row, 1) for row in components.to_dict("records")]
    profiles["percentiles"] = [_clean(row, 1) for row in percentiles.loc[players.index, METRIC_KEYS].to_dict("records")]
    profiles["hidden_value_reasons"] = [hidden_value_reasons(hidden.loc[i], players.loc[i]) for i in players.index]
    report |= {
        "threshold_minutes": MIN_MINUTES, "players": len(players),
        "score_weights": {"components": {k: {"label": label, "metrics": w} for k, (label, w) in COMPONENTS.items()},
                          "roles": ROLE_WEIGHTS},
        "hidden_value_weights": EXPOSURE_WEIGHTS,
        "notes": [
            "Scores compare players of one position group in the 2015/16 season of four leagues. They are not adjusted "
            "for league strength.",
            "Styles form a continuum, so clusters overlap (low silhouette). Read a label as the nearest typical "
            "style, not as a hard category.",
            "The hidden value index is not a market value: the platform has no price data.",
        ],
    }
    return bundle, report, profiles


def _clean(row: dict, digits: int) -> dict:
    """JSON-safe: nulls are dropped instead of stored as NaN."""
    return {k: round(float(v), digits) for k, v in row.items() if not np.isnan(v)}


def _role_probabilities(season_stats: pd.DataFrame, ids: pd.Index) -> dict[int, dict]:
    """Touch-map role probabilities from the CNN, when that model is trained."""
    try:
        from deep_learning.cnn.predict import role_probabilities
        from recommendation_engine.styles import _grid

        rows = season_stats.set_index("id").loc[ids]
        rows = rows[rows["touch_grid"].notna()]
        found = role_probabilities(np.stack([_grid(v) for v in rows["touch_grid"]]))
        return dict(zip(rows.index, found, strict=True))
    except (ImportError, ModelNotTrained):
        log.info("role_cnn is not trained yet: role probabilities stay empty")
        return {}


def write_profiles(profiles: pd.DataFrame, version: str, roles: dict[int, dict]) -> int:
    """Replace the whole table in one transaction, so readers never see a half-written state."""
    rows = [{
        "season_stats_id": int(i), "model_version": version, "performance_score": float(p.performance_score),
        "score_components": p.score_components, "percentiles": p.percentiles, "cluster_id": int(p.cluster_id),
        "cluster_label": p.cluster_label, "pca_x": round(float(p.pca_x), 4), "pca_y": round(float(p.pca_y), 4),
        "hidden_value_index": None if np.isnan(p.hidden_value_index) else float(p.hidden_value_index),
        "hidden_value_reasons": p.hidden_value_reasons, "role_probabilities": roles.get(i),
    } for i, p in zip(profiles.index, profiles.itertuples(), strict=True)]
    with session_scope() as session:
        session.execute(delete(PlayerProfile))
        session.execute(insert(PlayerProfile), rows)
    return len(rows)


def train() -> list[int]:
    folder = get_settings().processed_dir
    season_stats = pd.read_parquet(folder / "player_season_stats.parquet")
    matches = pd.read_parquet(folder / "matches.parquet")
    version = new_version()
    with tracked_run(f"players-{version}", model="player_clusters") as run:
        bundle, report, profiles = build_profiles(season_stats, matches)
        groups = report["groups"]
        params = {f"k_{g}": r["k"] for g, r in groups.items()} | {"min_minutes": MIN_MINUTES}
        metrics = {"silhouette": report["silhouette"], "players": len(profiles),
                   **{f"silhouette_{g}": r["silhouette"] for g, r in groups.items()},
                   **{f"stability_{g}": r["stability"] for g, r in groups.items()}}
        run.params(params)
        run.metrics(metrics)
        run.report(report)
        written = write_profiles(profiles, version, _role_probabilities(season_stats, profiles.index))
        model_id = register(name="player_clusters", version=version, algorithm="kmeans", task="clustering",
                            metrics=metrics, params=params, report=report, bundle=bundle, mlflow_run_id=run.run_id)
    log.info("registered player_clusters %s (id %s), %s profiles written: %s", version, model_id, written, metrics)
    return [model_id]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    train()
