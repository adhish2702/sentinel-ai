"""Small multiclass calibrators. Few parameters on purpose: validation has only two seasons."""

from __future__ import annotations

import numpy as np
from scipy.optimize import minimize_scalar
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss

from ml_engine.evaluation.metrics import expected_calibration_error


def _log(p: np.ndarray) -> np.ndarray:
    return np.log(np.clip(p, 1e-9, 1.0))


def _softmax(z: np.ndarray) -> np.ndarray:
    z = np.exp(z - z.max(axis=1, keepdims=True))
    return z / z.sum(axis=1, keepdims=True)


class TemperatureScaler:
    """One parameter: makes every probability more or less extreme, never changes the ranking."""

    name = "temperature scaling"

    def fit(self, p: np.ndarray, y: np.ndarray) -> TemperatureScaler:
        result = minimize_scalar(lambda t: log_loss(y, _softmax(_log(p) / t), labels=[0, 1, 2]),
                                 bounds=(0.3, 4.0), method="bounded")
        self.temperature = float(result.x)
        return self

    def transform(self, p: np.ndarray) -> np.ndarray:
        return _softmax(_log(p) / self.temperature)


class VectorScaler:
    """Regularised logistic regression on log-probabilities: can also shift the class balance."""

    name = "vector scaling"

    def fit(self, p: np.ndarray, y: np.ndarray) -> VectorScaler:
        self.model = LogisticRegression(alpha=1.0, max_iter=1000).fit(_log(p), y)
        return self

    def transform(self, p: np.ndarray) -> np.ndarray:
        return self.model.predict_proba(_log(p))


def choose_calibrator(p: np.ndarray, y: np.ndarray, folds: np.ndarray, min_gain: float = 0.0005):
    """Pick no calibration, temperature or vector scaling by log loss on held-out validation folds.

    Each fold (a season) is scored by a calibrator fitted on the others. A calibrator must beat the
    raw probabilities by ``min_gain``; the winner is refitted on all validation rows.
    Returns ``(calibrator or None, cross-fitted validation probabilities, comparison)``.
    """
    comparison = {"none": float(log_loss(y, p, labels=[0, 1, 2]))}
    best, best_p, best_loss = None, p, comparison["none"] - min_gain
    for factory in (TemperatureScaler, VectorScaler):
        held_out = np.empty_like(p)
        for fold in np.unique(folds):
            mask = folds == fold
            held_out[mask] = factory().fit(p[~mask], y[~mask]).transform(p[mask])
        loss = float(log_loss(y, held_out, labels=[0, 1, 2]))
        comparison[factory.name] = loss
        if loss < best_loss:
            best, best_p, best_loss = factory, held_out, loss
    one_hot = np.eye(3)[y]
    comparison["ece_raw"] = float(np.mean([expected_calibration_error(one_hot[:, k], p[:, k]) for k in range(3)]))
    comparison["ece_chosen"] = float(np.mean([expected_calibration_error(one_hot[:, k], best_p[:, k]) for k in range(3)]))
    return (best().fit(p, y) if best else None), best_p, comparison
