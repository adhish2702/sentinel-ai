"""Serve the active expected-goals model."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml_engine.feature_engineering.shot_features import shot_features
from shared.registry import load_active


def model_xg(shots: pd.DataFrame) -> np.ndarray:
    """Chance of a goal for each shot (columns as in the ``shots`` table), in row order."""
    if shots.empty:
        return np.empty(0)
    _, bundle = load_active("xg")
    return bundle["model"].predict_proba(shot_features(shots)[bundle["features"]])[:, 1]
