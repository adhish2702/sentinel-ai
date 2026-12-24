"""Probability-first evaluation for three-way match outcomes and for binary shot models.

Class order everywhere: 0 = home win, 1 = draw, 2 = away win.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    log_loss,
    precision_recall_fscore_support,
    roc_auc_score,
)

CLASSES = ("home", "draw", "away")
RESULT_CODES = {"H": 0, "D": 1, "A": 2}


def encode_result(result: pd.Series) -> np.ndarray:
    return result.map(RESULT_CODES).to_numpy(dtype=int)


def brier_multiclass(y: np.ndarray, p: np.ndarray) -> float:
    """Sum of squared errors over the classes, averaged over matches: 0 is perfect, 2 is worst."""
    return float(np.mean(np.sum((p - np.eye(p.shape[1])[y]) ** 2, axis=1)))


def reliability_points(outcome: np.ndarray, predicted: np.ndarray, bins: int = 10) -> list[dict]:
    """Equal-count bins: mean predicted probability against the observed frequency."""
    order = np.argsort(predicted, kind="stable")
    return [{"predicted": round(float(predicted[chunk].mean()), 4), "observed": round(float(outcome[chunk].mean()), 4),
             "count": len(chunk)} for chunk in np.array_split(order, bins) if len(chunk)]


def expected_calibration_error(outcome: np.ndarray, predicted: np.ndarray, bins: int = 10) -> float:
    points = reliability_points(outcome, predicted, bins)
    total = sum(p["count"] for p in points)
    return float(sum(p["count"] * abs(p["predicted"] - p["observed"]) for p in points) / total)


def outcome_metrics(y: np.ndarray, p: np.ndarray) -> dict:
    """Every number of ``api.ModelMetrics`` that depends only on predictions."""
    predicted = p.argmax(axis=1)
    labels = [0, 1, 2]
    precision, recall, f1, support = precision_recall_fscore_support(y, predicted, labels=labels, average=None, zero_division=0)
    one_hot = np.eye(3)[y]
    return {
        "log_loss": float(log_loss(y, p, labels=labels)),
        "brier": brier_multiclass(y, p),
        "accuracy": float(accuracy_score(y, predicted)),
        "precision_macro": float(precision.mean()),
        "recall_macro": float(recall.mean()),
        "f1_macro": float(f1.mean()),
        "roc_auc_ovr": float(np.mean([roc_auc_score(one_hot[:, k], p[:, k]) for k in labels])),
        # classwise error averaged over the three outcomes
        "ece": float(np.mean([expected_calibration_error(one_hot[:, k], p[:, k]) for k in labels])),
        "per_class": {name: {"precision": float(precision[k]), "recall": float(recall[k]), "f1": float(f1[k]),
                             "support": float(support[k]), "mean_predicted": float(p[:, k].mean()),
                             "observed_rate": float(one_hot[:, k].mean())}
                      for k, name in enumerate(CLASSES)},
        "confusion_matrix": confusion_matrix(y, predicted, labels=labels).tolist(),
        "calibration": [{"class": name, "points": reliability_points(one_hot[:, k], p[:, k])}
                        for k, name in enumerate(CLASSES)],
    }


def baseline_metrics(name: str, y: np.ndarray, p: np.ndarray, note: str = "") -> dict:
    return {"name": name, "log_loss": float(log_loss(y, p, labels=[0, 1, 2])),
            "accuracy": float(accuracy_score(y, p.argmax(axis=1))), "brier": brier_multiclass(y, p), "note": note}


def binary_metrics(y: np.ndarray, p: np.ndarray) -> dict:
    return {
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(np.mean((p - y) ** 2)),
        "roc_auc": float(roc_auc_score(y, p)),
        "average_precision": float(average_precision_score(y, p)),
        "ece": expected_calibration_error(y.astype(float), p),
        "goals_actual": int(y.sum()),
        "goals_expected": float(p.sum()),
    }


def paired_bootstrap(loss_a: np.ndarray, loss_b: np.ndarray, rounds: int = 2000, seed: int = 0) -> dict:
    """95% interval of mean(loss_a - loss_b), resampling matches. Negative favours a."""
    difference = loss_a - loss_b
    rng = np.random.default_rng(seed)
    means = np.array([difference[rng.integers(0, len(difference), len(difference))].mean() for _ in range(rounds)])
    low, high = np.percentile(means, [2.5, 97.5])
    return {"difference": float(difference.mean()), "low": float(low), "high": float(high)}


def match_log_losses(y: np.ndarray, p: np.ndarray) -> np.ndarray:
    return -np.log(np.clip(p[np.arange(len(y)), y], 1e-15, 1.0))


def whole_percentages(shares) -> list[int]:
    """Whole percentages that add up to 100 (largest remainder), as the web interface prints them."""
    exact = 100 * np.asarray(shares, dtype=float) / np.sum(shares)
    whole = np.floor(exact).astype(int)
    for i in np.argsort(whole - exact, kind="stable")[: 100 - whole.sum()]:
        whole[i] += 1
    return whole.tolist()
