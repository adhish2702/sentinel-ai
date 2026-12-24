"""Train, compare and register the match outcome models and the goals model.

Chronology is respected everywhere: hyperparameters come from expanding-window cross-validation inside
the training seasons, the algorithm and its calibration from the validation seasons, and the test
seasons are scored once at the end. The registered models are exactly the evaluated ones.
"""

from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.model_selection import ParameterSampler
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml_engine.evaluation.calibration import choose_calibrator
from ml_engine.evaluation.metrics import (
    baseline_metrics,
    encode_result,
    match_log_losses,
    outcome_metrics,
    paired_bootstrap,
)
from ml_engine.explainability.shap_tools import ShapExplainer, global_summary
from ml_engine.feature_engineering.elo import RatingParams
from ml_engine.feature_engineering.match_features import FEATURE_BY_KEY, FEATURE_KEYS, build_features
from ml_engine.training.estimators import CANDIDATES, SEED, CalibratedOutcomeModel, Candidate
from ml_engine.training.goals import fit_goals
from shared.config import get_settings
from shared.registry import artifact_dir, new_version, register
from shared.tracking import tracked_run

log = logging.getLogger("sentinel.train.match_outcome")

LAST_TRAIN_SEASON = "2021/2022"
VALIDATION_SEASONS = ("2022/2023", "2023/2024")
FIRST_TEST_SEASON = "2024/2025"
CV_SEASONS = ("2018/2019", "2019/2020", "2020/2021", "2021/2022")
TEST_PREDICTIONS_FILE = "test_predictions.parquet"


def split_masks(matches: pd.DataFrame) -> dict[str, np.ndarray]:
    """Boolean masks. The first season of each league only warms up ratings and form."""
    season = matches["season"]
    warm_up = (season == matches.groupby("competition_id")["season"].transform("min")).to_numpy()
    return {
        "train": (season <= LAST_TRAIN_SEASON).to_numpy() & ~warm_up,
        "validation": season.isin(VALIDATION_SEASONS).to_numpy(),
        "test": (season >= FIRST_TEST_SEASON).to_numpy(),
    }


def season_folds(seasons: np.ndarray, checks: tuple[str, ...] = CV_SEASONS) -> list[tuple[np.ndarray, np.ndarray]]:
    """Expanding window: train on every season before the one being checked."""
    return [(np.flatnonzero(seasons < check), np.flatnonzero(seasons == check))
            for check in checks if (seasons < check).any() and (seasons == check).any()]


def search(candidate: Candidate, x: pd.DataFrame, y: np.ndarray, folds: list, trials: int) -> tuple[dict, float]:
    results = []
    for params in ParameterSampler(candidate.space, trials, random_state=SEED):
        losses, sizes = [], []
        for fit_rows, check_rows in folds:
            model = candidate.build(**params).fit(x.iloc[fit_rows], y[fit_rows])
            losses.append(log_loss(y[check_rows], model.predict_proba(x.iloc[check_rows]), labels=[0, 1, 2]))
            sizes.append(len(check_rows))
        results.append((float(np.average(losses, weights=sizes)), params))
    loss, params = min(results, key=lambda r: r[0])
    return {k: (v.item() if isinstance(v, np.generic) else v) for k, v in params.items()}, loss


def _period(matches: pd.DataFrame, mask: np.ndarray) -> str:
    part = matches.loc[mask]
    return f"{part['season'].min()} to {part['season'].max()} ({part['date'].min()} to {part['date'].max()})"


def _league_baseline(matches: pd.DataFrame, train: np.ndarray, test: np.ndarray, y: np.ndarray) -> np.ndarray:
    rates = {comp: np.bincount(y[train & (matches["competition_id"] == comp).to_numpy()], minlength=3)
             for comp in matches["competition_id"].unique()}
    overall = np.bincount(y[train], minlength=3)
    rows = [rates[c] if rates[c].sum() else overall for c in matches.loc[test, "competition_id"]]
    p = np.array(rows, dtype=float)
    return p / p.sum(axis=1, keepdims=True)


def fit_match_outcome(matches: pd.DataFrame, *, trials: int | None = None,
                      candidates: list[Candidate] | None = None, on_candidate=None) -> tuple[dict, dict, dict, pd.DataFrame]:
    """Return ``(bundle, metrics, report, test predictions)`` without touching the registry."""
    params = RatingParams()
    matches = matches.sort_values(["date", "id"]).reset_index(drop=True)
    started = time.perf_counter()
    x = build_features(matches, params).reset_index(drop=True)
    log.info("features for %s matches in %.1fs", len(x), time.perf_counter() - started)
    y = encode_result(matches["result"])
    masks = split_masks(matches)
    train, validation, test = masks["train"], masks["validation"], masks["test"]
    x_train, x_val, x_test = x[train], x[validation], x[test]
    folds = season_folds(matches.loc[train, "season"].to_numpy())
    val_seasons = matches.loc[validation, "season"].to_numpy()

    rows, models, selection = [], {}, {}
    for candidate in candidates or CANDIDATES:
        began = time.perf_counter()
        best, cv_loss = search(candidate, x_train, y[train], folds, trials or candidate.trials)
        fit_began = time.perf_counter()
        estimator = candidate.build(**best).fit(x_train, y[train])
        fit_seconds = time.perf_counter() - fit_began
        raw = np.asarray(estimator.predict_proba(x_val), dtype=float)
        calibrator, held_out, comparison = choose_calibrator(raw, y[validation], val_seasons)
        model = CalibratedOutcomeModel(candidate.key, candidate.label, estimator, calibrator, FEATURE_KEYS)
        models[candidate.key] = model
        validation_loss = float(log_loss(y[validation], held_out, labels=[0, 1, 2]))
        selection[candidate.key] = {"validation_log_loss": validation_loss, "calibration": comparison,
                                    "calibrator": calibrator.name if calibrator else "none", "params": best,
                                    "search_seconds": round(fit_began - began, 1)}
        rows.append({"algorithm": candidate.key, "label": candidate.label, "is_active": False,
                     "cv_log_loss": cv_loss, "validation_log_loss": validation_loss,
                     "fit_seconds": round(fit_seconds, 2), **outcome_metrics(y[test], model.predict_proba(x_test))})
        log.info("%s cv=%.4f val=%.4f (%s) test=%.4f in %.0fs", candidate.key, cv_loss, validation_loss,
                 selection[candidate.key]["calibrator"], rows[-1]["log_loss"], time.perf_counter() - began)
        if on_candidate:
            on_candidate(rows[-1], selection[candidate.key])

    active = min(rows, key=lambda r: r["validation_log_loss"])["algorithm"]
    for row in rows:
        row["is_active"] = row["algorithm"] == active
    rows.sort(key=lambda r: r["validation_log_loss"])
    active_row = next(r for r in rows if r["is_active"])
    p_active = models[active].predict_proba(x_test)

    # ---- baselines on the same test matches
    prior = np.tile(np.bincount(y[train], minlength=3) / train.sum(), (test.sum(), 1))
    elo_only = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)).fit(x_train[["elo_diff"]], y[train])
    p_elo = elo_only.predict_proba(x_test[["elo_diff"]])
    baselines = [
        baseline_metrics("Class prior", y[test], prior, "Outcome shares of the training seasons for every match"),
        baseline_metrics("League outcome rates", y[test], _league_baseline(matches, train, test, y),
                         "Home, draw and away shares of each league in the training seasons"),
        baseline_metrics("Elo only", y[test], p_elo, "Logistic regression on the Elo rating gap alone"),
    ]
    gain = paired_bootstrap(match_log_losses(y[test], p_active), match_log_losses(y[test], p_elo))

    goals = matches[["home_goals", "away_goals"]].to_numpy(float)
    goals_model, goals_report = fit_goals(x_train, goals[train], x_val, goals[validation], x_test, goals[test], y[test])
    log.info("goals model: %s", goals_report["test"])

    # ---- explanations of the active model
    kind = next(c.explainer for c in (candidates or CANDIDATES) if c.key == active)
    background = x_train.sample(min(400, len(x_train)), random_state=SEED)
    explainer = ShapExplainer(models[active].estimator, kind or "agnostic", background)
    sample = x_test.sample(min(2000 if kind else 150, len(x_test)), random_state=SEED)
    values, _ = explainer.values(sample)
    info = {k: (f.label, f.group) for k, f in FEATURE_BY_KEY.items()}
    explanation = {
        "method": f"{explainer.method}, {explainer.output_space}, {len(sample):,} held-out matches. "
                  "Importance is averaged over the three outcomes; direction and curves are for a home win.",
        **global_summary(values, sample, info, output=0),
        "limitations": [
            "Values describe what the model learned from past results, not what causes results.",
            "Rating, points and goal features overlap, so credit is shared between them and single values can look odd.",
            "Injuries, line-ups, transfers, cup and European matches are not in the data.",
        ],
    }

    per_league = [{"competition": name, "matches": int(mask.sum()),
                   "log_loss": float(log_loss(y[test][mask], p_active[mask], labels=[0, 1, 2])),
                   "elo_only_log_loss": float(log_loss(y[test][mask], p_elo[mask], labels=[0, 1, 2]))}
                  for name in sorted(matches["competition"].unique())
                  if (mask := (matches.loc[test, "competition"] == name).to_numpy()).any()] \
        if "competition" in matches else []

    label = active_row["label"]
    verdict = ("better than" if gain["high"] < 0 else "worse than" if gain["low"] > 0 else "not clearly different from")
    report = {
        "train_period": _period(matches, train), "validation_period": _period(matches, validation),
        "test_period": _period(matches, test), "train_rows": int(train.sum()),
        "validation_rows": int(validation.sum()), "test_rows": int(test.sum()),
        "models": rows, "baselines": baselines, "selection": selection, "goals_model": goals_report,
        "per_league": per_league, "log_loss_minus_elo_only": gain, "features": FEATURE_KEYS,
        "global_explanation": explanation,
        "notes": [
            f"{label} is active because it had the lowest log loss on the validation seasons. Test results played no part.",
            f"On the test seasons its log loss is {active_row['log_loss']:.4f} against {baselines[2]['log_loss']:.4f} for "
            f"Elo only: {verdict} the baseline (95% interval of the difference {gain['low']:+.4f} to {gain['high']:+.4f}).",
            "The served models are exactly the evaluated ones. They were not refitted on validation or test seasons; "
            "ratings and form are updated with every new result.",
            "The support vector machine is an approximation: the RBF kernel is mapped with 300 landmark points "
            "(Nystroem) because an exact kernel machine is too slow for this many matches.",
            "Draws are rarely the single most likely result, so models seldom predict one and macro F1 stays low.",
            "Features come only from results before the day of each match. The first season of each league only "
            "warms up the ratings and is not used for training.",
            "Brier score is summed over the three outcomes (0 is best, 2 is worst). ECE is averaged over them.",
        ],
    }
    metrics = {k: active_row[k] for k in ("log_loss", "brier", "accuracy", "f1_macro", "precision_macro", "recall_macro",
                                          "roc_auc_ovr", "ece", "cv_log_loss", "validation_log_loss")}
    metrics |= {"elo_only_log_loss": baselines[2]["log_loss"], "class_prior_log_loss": baselines[0]["log_loss"],
                "goals_poisson_deviance": goals_report["test"]["poisson_deviance"]}

    predictions = matches.loc[test, ["id", "date", "season", "competition_id", "home_team_id", "away_team_id", "result"]]
    predictions = predictions.rename(columns={"id": "match_id"}).reset_index(drop=True)
    predictions[["p_home", "p_draw", "p_away"]] = p_active
    predictions[["elo_home", "elo_draw", "elo_away"]] = p_elo

    bundle = {
        "active": active, "models": models, "goals": goals_model, "elo_only": elo_only, "rating_params": params,
        "features": FEATURE_KEYS, "explainer_kind": kind or "agnostic", "shap_background": background,
        # LIME needs complete rows, so gaps are filled with the training medians
        "lime_background": x_train.fillna(x_train.median()).sample(min(3000, len(x_train)), random_state=SEED),
        "feature_medians": x_train.median().to_dict(),
        "feature_quantiles": x_train.quantile([0.1, 0.25, 0.5, 0.75, 0.9]),
    }
    return bundle, metrics, report, predictions


def train() -> list[int]:
    matches = pd.read_parquet(get_settings().processed_dir / "matches.parquet")
    version = new_version()

    def log_candidate(row: dict, chosen: dict) -> None:
        with tracked_run(f"match_outcome-{row['algorithm']}-{version}", model="match_outcome",
                         tags={"stage": "candidate", "algorithm": row["algorithm"]}) as candidate_run:
            candidate_run.params({**chosen["params"], "calibrator": chosen["calibrator"]})
            candidate_run.metrics({k: v for k, v in row.items() if isinstance(v, float)})

    bundle, metrics, report, predictions = fit_match_outcome(matches, on_candidate=log_candidate)
    predictions.to_parquet(artifact_dir("match_outcome", version) / TEST_PREDICTIONS_FILE, index=False)
    chosen = report["selection"][bundle["active"]]
    params = {"algorithm": bundle["active"], **chosen["params"], "calibrator": chosen["calibrator"],
              "features": len(FEATURE_KEYS), "goals_algorithm": report["goals_model"]["algorithm"]}
    with tracked_run(f"match_outcome-{version}", model="match_outcome", tags={"stage": "registered"}) as run:
        run.params(params)
        run.metrics(metrics)
        run.report(report)
        model_id = register(name="match_outcome", version=version, algorithm=bundle["active"],
                            task="multiclass_classification", metrics=metrics, params=params, report=report,
                            bundle=bundle, mlflow_run_id=run.run_id)
    log.info("registered match_outcome %s (id %s): %s", version, model_id, metrics)
    return [model_id]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    train()
