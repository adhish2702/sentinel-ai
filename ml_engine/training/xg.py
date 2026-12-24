"""Train the expected-goals model on StatsBomb shots and compare it with StatsBomb's own xG."""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from scipy.stats import loguniform, randint, uniform
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.model_selection import GroupKFold, GroupShuffleSplit, ParameterSampler
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from ml_engine.evaluation.metrics import binary_metrics, paired_bootstrap, reliability_points
from ml_engine.explainability.shap_tools import ShapExplainer, global_summary
from ml_engine.feature_engineering.shot_features import SHOT_FEATURE_KEYS, SHOT_FEATURES, shot_features
from shared.config import get_settings
from shared.registry import new_version, register
from shared.tracking import tracked_run

log = logging.getLogger("sentinel.train.xg")
SEED, N_JOBS = 7, 6
# physical common sense: closer, wider and less crowded shots are never worth less
_MONOTONE = {"distance": -1, "angle": 1, "defenders_in_cone": -1}
MONOTONE = [_MONOTONE.get(k, 0) for k in SHOT_FEATURE_KEYS]


def _logistic(**params) -> Pipeline:
    return Pipeline([("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                     ("scale", StandardScaler()), ("model", LogisticRegression(max_iter=2000, **params))])


def _lightgbm(**params) -> Pipeline:
    return Pipeline([("model", LGBMClassifier(n_jobs=N_JOBS, random_state=SEED, verbose=-1, subsample_freq=1,
                                              monotone_constraints=MONOTONE, **params))])


def _xgboost(**params) -> Pipeline:
    return Pipeline([("model", XGBClassifier(n_jobs=N_JOBS, random_state=SEED, tree_method="hist",
                                             monotone_constraints=tuple(MONOTONE), **params))])


_BOOSTING = {"n_estimators": randint(100, 450), "learning_rate": loguniform(0.015, 0.08),
             "subsample": uniform(0.6, 0.35), "colsample_bytree": uniform(0.5, 0.45), "reg_lambda": loguniform(0.5, 30)}
CANDIDATES = {
    "logistic_regression": ("Logistic regression", _logistic, {"alpha": loguniform(0.1, 1000)}, 6, "linear"),
    "lightgbm": ("LightGBM", _lightgbm,
                 {**_BOOSTING, "num_leaves": randint(5, 32), "min_child_samples": randint(30, 250)}, 14, "tree"),
    "xgboost": ("XGBoost", _xgboost,
                {**_BOOSTING, "max_depth": randint(2, 6), "min_child_weight": loguniform(3, 60)}, 14, "tree"),
}


def fit_xg(shots: pd.DataFrame, *, trials: int | None = None, folds: int = 4) -> tuple[dict, dict, dict]:
    """Return ``(bundle, metrics, report)``. Whole matches are kept on one side of every split."""
    shots = shots.reset_index(drop=True)
    features, y = shot_features(shots), shots["is_goal"].astype(int).to_numpy()
    groups = shots["match_id"].to_numpy()
    train, test = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED).split(features, y, groups))
    splits = list(GroupKFold(n_splits=folds).split(features.iloc[train], y[train], groups[train]))

    compared, fitted = [], {}
    for key, (label, build, space, default_trials, kind) in CANDIDATES.items():
        started, results = time.perf_counter(), []
        for params in ParameterSampler(space, trials or default_trials, random_state=SEED):
            losses = []
            for fit_rows, check_rows in splits:
                model = build(**params).fit(features.iloc[train[fit_rows]], y[train[fit_rows]])
                p = model.predict_proba(features.iloc[train[check_rows]])[:, 1]
                losses.append(log_loss(y[train[check_rows]], p, labels=[0, 1]))
            results.append((float(np.mean(losses)), params))
        cv_loss, params = min(results, key=lambda r: r[0])
        model = build(**params).fit(features.iloc[train], y[train])
        p_test = model.predict_proba(features.iloc[test])[:, 1]
        fitted[key] = (model, kind, p_test)
        compared.append({"algorithm": key, "label": label, "cv_log_loss": cv_loss, "params": _plain(params),
                         "seconds": round(time.perf_counter() - started, 1), **binary_metrics(y[test], p_test)})
        log.info("%s cv=%.4f test=%.4f", key, cv_loss, compared[-1]["log_loss"])

    best = min(compared, key=lambda r: r["cv_log_loss"])  # chosen on training matches only
    model, kind, p_test = fitted[best["algorithm"]]
    theirs = shots["xg"].to_numpy(float)[test]
    open_play = ~(shots["shot_type"].to_numpy()[test] == "Penalty")
    base_rate = np.full(len(test), y[train].mean())
    loss = lambda p: -(y[test] * np.log(p) + (1 - y[test]) * np.log(1 - p))  # noqa: E731

    explainer = ShapExplainer(model, kind, features.iloc[train].sample(min(500, len(train)), random_state=SEED))
    sample = features.iloc[test].sample(min(3000, len(test)), random_state=SEED)
    values, _ = explainer.values(sample)
    report = {
        "split": {"train_shots": len(train), "test_shots": len(test),
                  "train_matches": int(pd.Series(groups[train]).nunique()),
                  "test_matches": int(pd.Series(groups[test]).nunique()),
                  "method": "80/20 split by match, hyperparameters by grouped cross-validation on training matches"},
        "comparison": compared,
        "statsbomb": binary_metrics(y[test], theirs),
        "base_rate": {"log_loss": float(np.mean(loss(base_rate))), "brier": float(np.mean((base_rate - y[test]) ** 2))},
        "without_penalties": {"model": binary_metrics(y[test][open_play], p_test[open_play]),
                              "statsbomb": binary_metrics(y[test][open_play], theirs[open_play])},
        "log_loss_minus_statsbomb": paired_bootstrap(loss(p_test), loss(np.clip(theirs, 1e-6, 1 - 1e-6))),
        "correlation_with_statsbomb": float(np.corrcoef(p_test, theirs)[0, 1]),
        "calibration": {"model": reliability_points(y[test].astype(float), p_test),
                        "statsbomb": reliability_points(y[test].astype(float), theirs)},
        "global_explanation": {
            "method": f"SHAP {'TreeExplainer' if kind == 'tree' else 'LinearExplainer'}, log-odds of a goal, "
                      f"{len(sample):,} held-out shots",
            **global_summary(values, sample, SHOT_FEATURES, output=0),
            "limitations": [
                "Values describe what the model learned, not what causes goals.",
                "Distance and visible angle move together, so credit is shared between them.",
                "Who takes the shot is not an input: the model rates chances, not finishers.",
            ],
        },
        "notes": [
            "Inputs are known when the ball is struck. The outcome and StatsBomb's xG are never inputs.",
            "StatsBomb's model may have been trained on these very matches; ours is scored on unseen matches.",
            "Trained on four men's leagues in 2015/16 only.",
        ],
    }
    metrics = {k: best[k] for k in ("log_loss", "brier", "roc_auc", "average_precision", "ece", "cv_log_loss")}
    metrics |= {"statsbomb_log_loss": report["statsbomb"]["log_loss"], "statsbomb_brier": report["statsbomb"]["brier"],
                "statsbomb_roc_auc": report["statsbomb"]["roc_auc"], "statsbomb_ece": report["statsbomb"]["ece"]}
    bundle = {"model": model, "features": SHOT_FEATURE_KEYS, "algorithm": best["algorithm"], "label": best["label"],
              "params": best["params"]}
    return bundle, metrics, report


def _plain(params: dict) -> dict:
    return {k: (v.item() if isinstance(v, np.generic) else v) for k, v in params.items()}


def train() -> list[int]:
    shots = pd.read_parquet(get_settings().processed_dir / "shots.parquet")
    version = new_version()
    with tracked_run(f"xg-{version}", model="xg") as run:
        bundle, metrics, report = fit_xg(shots)
        run.params({"algorithm": bundle["algorithm"], **bundle["params"], "features": len(SHOT_FEATURE_KEYS)})
        run.metrics(metrics)
        for row in report["comparison"]:
            run.metrics({row["algorithm"]: {k: row[k] for k in ("cv_log_loss", "log_loss", "brier", "roc_auc")}})
        run.report(report)
        model_id = register(name="xg", version=version, algorithm=bundle["algorithm"], task="binary_classification",
                            metrics=metrics, params=bundle["params"], report=report, bundle=bundle,
                            mlflow_run_id=run.run_id)
    log.info("registered xg %s (id %s): %s", version, model_id, metrics)
    return [model_id]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    train()
