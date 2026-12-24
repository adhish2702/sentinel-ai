"""Expected goals per side before kick-off: two Poisson regressions with a Dixon-Coles correction."""

from __future__ import annotations

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from scipy.optimize import minimize_scalar
from sklearn.impute import SimpleImputer
from sklearn.linear_model import PoissonRegressor
from sklearn.metrics import mean_poisson_deviance
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ml_engine.evaluation.metrics import outcome_metrics
from ml_engine.prediction.scorelines import outcome_probabilities, score_matrix


class GoalsModel:
    """Goal rates for both sides. ``rho`` is the Dixon-Coles dependence (0 = independent Poissons)."""

    def __init__(self, home: Pipeline, away: Pipeline, rho: float, features: list[str], algorithm: str) -> None:
        self.home, self.away, self.rho, self.features, self.algorithm = home, away, rho, features, algorithm

    def rates(self, frame: pd.DataFrame) -> np.ndarray:
        x = frame[self.features]
        return np.clip(np.column_stack([self.home.predict(x), self.away.predict(x)]), 0.05, 7.0)

    def matrices(self, frame: pd.DataFrame) -> list[np.ndarray]:
        return [score_matrix(h, a, self.rho) for h, a in self.rates(frame)]


def _linear(alpha: float) -> Pipeline:
    return Pipeline([("impute", SimpleImputer(strategy="median", keep_empty_features=True)), ("scale", StandardScaler()),
                     ("model", PoissonRegressor(alpha=alpha, max_iter=1000))])


def _boosted(leaves: int) -> Pipeline:
    return Pipeline([("model", LGBMRegressor(objective="poisson", n_estimators=250, learning_rate=0.03, num_leaves=leaves,
                                             min_child_samples=150, colsample_bytree=0.5, subsample=0.8, subsample_freq=1,
                                             reg_lambda=10, n_jobs=6, random_state=7, verbose=-1))])


_OPTIONS = {"poisson_glm": (_linear, (0.01, 0.1, 0.5, 1.0)), "lightgbm_poisson": (_boosted, (4, 8))}
LABELS = {"poisson_glm": "Poisson regression", "lightgbm_poisson": "LightGBM with Poisson loss"}


def _score_log_loss(rates: np.ndarray, goals: np.ndarray, rho: float) -> float:
    capped = np.minimum(goals, 10).astype(int)
    return float(-np.mean([np.log(score_matrix(h, a, rho)[i, j])
                           for (h, a), (i, j) in zip(rates, capped, strict=True)]))


def fit_goals(train: pd.DataFrame, train_goals: np.ndarray, validation: pd.DataFrame, validation_goals: np.ndarray,
              test: pd.DataFrame, test_goals: np.ndarray, test_outcome: np.ndarray) -> tuple[GoalsModel, dict]:
    """Choose the algorithm and the correction on validation, report on test."""
    trials = []
    for key, (build, settings) in _OPTIONS.items():
        for setting in settings:
            models = [build(setting).fit(train, train_goals[:, side]) for side in (0, 1)]
            deviance = np.mean([mean_poisson_deviance(validation_goals[:, side], models[side].predict(validation))
                                for side in (0, 1)])
            trials.append((float(deviance), key, setting, models))
    deviance, key, setting, (home, away) = min(trials, key=lambda t: t[0])

    model = GoalsModel(home, away, 0.0, list(train.columns), key)
    sample = np.random.default_rng(0).permutation(len(train))[:6000]
    train_rates = model.rates(train.iloc[sample])
    rho = float(minimize_scalar(lambda r: _score_log_loss(train_rates, train_goals[sample], r),
                                bounds=(-0.2, 0.2), method="bounded").x)
    validation_rates = model.rates(validation)
    plain, corrected = (_score_log_loss(validation_rates, validation_goals, r) for r in (0.0, rho))
    if corrected < plain:
        model.rho = rho

    test_rates = model.rates(test)
    implied = np.array([outcome_probabilities(m) for m in model.matrices(test)])
    prior = np.tile(train_goals.mean(axis=0), (len(test), 1))
    report = {
        "algorithm": key, "label": LABELS[key], "setting": setting, "dixon_coles_rho": round(model.rho, 4),
        "dixon_coles_kept": model.rho != 0.0,
        "validation": {"poisson_deviance": deviance, "scoreline_log_loss": plain, "scoreline_log_loss_corrected": corrected},
        "candidates": [{"algorithm": k, "setting": s, "validation_deviance": d} for d, k, s, _ in trials],
        "test": {
            "poisson_deviance": float(np.mean([mean_poisson_deviance(test_goals[:, s], test_rates[:, s]) for s in (0, 1)])),
            "poisson_deviance_constant": float(np.mean([mean_poisson_deviance(test_goals[:, s], prior[:, s]) for s in (0, 1)])),
            "mean_absolute_error": float(np.abs(test_goals - test_rates).mean()),
            "scoreline_log_loss": _score_log_loss(test_rates, test_goals, model.rho),
            "mean_goals_predicted": [float(v) for v in test_rates.mean(axis=0)],
            "mean_goals_actual": [float(v) for v in test_goals.mean(axis=0)],
            "implied_outcome": {k: v for k, v in outcome_metrics(test_outcome, implied).items()
                                if k in {"log_loss", "brier", "accuracy", "ece"}},
        },
    }
    return model, report
