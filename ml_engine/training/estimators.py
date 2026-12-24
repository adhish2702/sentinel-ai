"""Candidate algorithms for the match outcome model and their search spaces."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from scipy.stats import loguniform, randint, uniform
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.kernel_approximation import Nystroem
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC
from xgboost import XGBClassifier

N_JOBS = 6
SEED = 7


class NystroemSVM(BaseEstimator, ClassifierMixin):
    """RBF support vector machine made tractable for ~20,000 rows.

    An exact kernel SVM scales between quadratically and cubically with the rows. Here the kernel is
    approximated with ``n_components`` landmark points (Nystroem) and a linear SVM is trained on that
    map. Decision values become probabilities through a multinomial logistic layer fitted on
    predictions for later matches than each fold was trained on (rows must be in time order).
    """

    def __init__(self, C: float = 0.01, gamma: float = 0.01, n_components: int = 300, folds: int = 4,
                 random_state: int = SEED) -> None:
        self.C, self.gamma, self.n_components, self.folds = C, gamma, n_components, folds
        self.random_state = random_state

    def _new_machine(self) -> Pipeline:
        return Pipeline([
            ("kernel", Nystroem(gamma=self.gamma, n_components=self.n_components, random_state=self.random_state)),
            ("svm", LinearSVC(C=self.C, dual=False, random_state=self.random_state)),
        ])

    def fit(self, X, y) -> NystroemSVM:
        X, y = np.asarray(X), np.asarray(y)
        self.classes_ = np.unique(y)
        decisions, targets = [], []
        for train, later in TimeSeriesSplit(n_splits=self.folds).split(X):
            decisions.append(self._new_machine().fit(X[train], y[train]).decision_function(X[later]))
            targets.append(y[later])
        self.probability_ = LogisticRegression(max_iter=1000).fit(np.vstack(decisions), np.concatenate(targets))
        self.machine_ = self._new_machine().fit(X, y)
        return self

    def predict_proba(self, X) -> np.ndarray:
        return self.probability_.predict_proba(self.machine_.decision_function(np.asarray(X)))

    def predict(self, X) -> np.ndarray:
        return self.classes_[self.predict_proba(X).argmax(axis=1)]


def _with_preprocessing(model) -> Pipeline:
    return Pipeline([("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                     ("scale", StandardScaler()), ("model", model)])


def _logistic(**params) -> Pipeline:
    return _with_preprocessing(LogisticRegression(max_iter=2000, **params))


def _svm(**params) -> Pipeline:
    return _with_preprocessing(NystroemSVM(**params))


def _forest(**params) -> Pipeline:
    return Pipeline([("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                     ("model", RandomForestClassifier(n_estimators=300, n_jobs=N_JOBS, random_state=SEED, **params))])


def _xgboost(**params) -> Pipeline:
    return Pipeline([("model", XGBClassifier(objective="multi:softprob", tree_method="hist", n_jobs=N_JOBS,
                                             random_state=SEED, **params))])


def _lightgbm(**params) -> Pipeline:
    return Pipeline([("model", LGBMClassifier(objective="multiclass", n_jobs=N_JOBS, random_state=SEED, verbose=-1,
                                              subsample_freq=1, **params))])


@dataclass(frozen=True)
class Candidate:
    key: str
    label: str
    build: Callable[..., Pipeline]
    space: dict
    trials: int
    explainer: str | None  # linear | tree | None


CANDIDATES: list[Candidate] = [
    Candidate("logistic_regression", "Logistic regression", _logistic, {"alpha": loguniform(1.0, 10000.0)}, 14, "linear"),
    Candidate("random_forest", "Random forest", _forest,
              {"max_depth": randint(5, 14), "min_samples_leaf": randint(15, 80), "max_features": uniform(0.15, 0.45)},
              8, "tree"),
    Candidate("xgboost", "XGBoost", _xgboost,
              {"n_estimators": randint(120, 500), "learning_rate": loguniform(0.01, 0.06), "max_depth": randint(2, 5),
               "min_child_weight": loguniform(5, 80), "subsample": uniform(0.6, 0.35),
               "colsample_bytree": uniform(0.3, 0.6), "reg_lambda": loguniform(0.5, 40)}, 16, "tree"),
    Candidate("lightgbm", "LightGBM", _lightgbm,
              {"n_estimators": randint(120, 500), "learning_rate": loguniform(0.01, 0.06), "num_leaves": randint(4, 24),
               "min_child_samples": randint(40, 300), "subsample": uniform(0.6, 0.35),
               "colsample_bytree": uniform(0.3, 0.6), "reg_lambda": loguniform(0.5, 40)}, 16, "tree"),
    Candidate("svm", "SVM (RBF, Nystroem approximation)", _svm,
              {"C": loguniform(1e-3, 0.3), "gamma": loguniform(5e-4, 0.02)}, 8, None),
]
CANDIDATE_BY_KEY = {c.key: c for c in CANDIDATES}


class CalibratedOutcomeModel:
    """A fitted pipeline plus the calibrator chosen on validation. Picklable and self-contained."""

    def __init__(self, key: str, label: str, estimator: Pipeline, calibrator, features: list[str]) -> None:
        self.key, self.label, self.estimator, self.calibrator, self.features = key, label, estimator, calibrator, features

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        p = np.asarray(self.estimator.predict_proba(frame[self.features]), dtype=float)
        p = self.calibrator.transform(p) if self.calibrator is not None else p
        return p / p.sum(axis=1, keepdims=True)
