"""Fixture predictions and the measured quality of the models."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from nlp_engine.text import join_words
from nlp_engine.tools.base import ToolResult, failure
from nlp_engine.tools.entities import resolve_team
from nlp_engine.tools.teams import as_of, unresolved_team
from shared.db import session_scope
from shared.db.models import ModelVersion
from shared.registry import ModelNotTrained

DISCLAIMER = "This is a statistical estimate from past league results, not a certainty and not betting advice."


def predict_fixture(home_team: str, away_team: str) -> list[ToolResult]:
    """Outcome probabilities for a fixture, and what drives them."""
    clubs = []
    for name in (home_team, away_team):
        found = resolve_team(name)
        if not found.match:
            return [unresolved_team(name, found)]
        clubs.append(found.match)
    home, away = clubs
    if home.id == away.id:
        return [failure("not_found", "The same team twice", "Name two different teams.")]
    from ml_engine.prediction.match import explain_match, predict_match

    try:
        prediction = predict_match(home.id, away.id)
        explanation = explain_match(home.id, away.id)
    except ModelNotTrained:
        return [failure("unavailable", "Predictions are not available",
                        "The match outcome model has not been trained yet, so there is no prediction.")]
    except (LookupError, ValueError) as exc:
        return [failure("unavailable", f"No prediction for {home.name} vs {away.name}", str(exc))]
    p = prediction["probabilities"]
    percent = {k: round(100 * p[k], 1) for k in ("home", "draw", "away")}
    rows: list[dict[str, Any]] = [
        {"outcome": f"{home.name} win", "probability_pct": percent["home"]},
        {"outcome": "Draw", "probability_pct": percent["draw"]},
        {"outcome": f"{away.name} win", "probability_pct": percent["away"]},
    ]
    scorelines = [{"score": f"{s['home']}-{s['away']}", "probability_pct": round(100 * s["probability"], 1)}
                  for s in prediction["likely_scorelines"][:5]]
    goals = round(prediction["expected_home_goals"], 2), round(prediction["expected_away_goals"], 2)
    forecast = ToolResult(
        title=f"Prediction, {home.name} vs {away.name}",
        detail=f"{home.name} at home to {away.name}. Expected goals {goals[0]} to {goals[1]}. "
               f"Model {prediction['model_version']}, confidence {prediction['confidence']['level']}. "
               f"{prediction['confidence']['note']}",
        rows=rows + [{"outcome": f"Score {s['score']}", "probability_pct": s["probability_pct"]} for s in scorelines],
        link=f"/predictions?home={home.id}&away={away.id}", notes=[*prediction["warnings"], as_of(), DISCLAIMER],
        facts={"home": home, "away": away, "percent": percent, "goals": goals, "scorelines": scorelines,
               "confidence": prediction["confidence"], "raw": prediction},
    )
    drivers = [{
        "factor": c["label"], "value": round(c["value"], 2) if c["value"] is not None else None,
        "contribution": round(c["contribution"], 3),
        "effect": "raises" if c["contribution"] > 0 else "lowers",
    } for c in explanation["shap"][:6]]
    outcome = {"home": f"{home.name} win", "draw": "draw", "away": f"{away.name} win"}[explanation["explained_class"]]
    why = ToolResult(
        title=f"What drives the prediction, {home.name} vs {away.name}",
        detail=f"SHAP contributions to '{outcome}' in {explanation['output_space']}. They describe the model, not causes.",
        rows=drivers, link=f"/predictions?home={home.id}&away={away.id}", notes=list(explanation["limitations"][:2]),
        facts={"outcome": outcome, "drivers": drivers, "narrative": list(explanation["narrative"]),
               "agreement": explanation.get("agreement")},
    )
    return [forecast, why]


_METRIC_LABELS = {
    "log_loss": "Log loss (lower is better)", "accuracy": "Accuracy", "brier": "Brier score (lower is better)",
    "f1_macro": "Macro F1", "roc_auc_ovr": "ROC AUC", "roc_auc": "ROC AUC", "ece": "Calibration error (lower is better)",
}
_UNLABELLED = ("player_clusters", "player_anomaly", "match_anomaly", "player_autoencoder")


def model_quality(model: str | None = None) -> ToolResult:
    """Measured test results of the active models, from the registry."""
    with session_scope() as session:
        query = select(ModelVersion).where(ModelVersion.is_active).order_by(ModelVersion.name)
        versions = list(session.scalars(query.where(ModelVersion.name == model) if model else query))
    if not versions:
        what = f"the {model.replace('_', ' ')} model" if model else "any model"
        return failure("unavailable", "No trained model", f"There is no trained version of {what} yet.")
    rows = []
    for v in versions:
        numeric = {k: x for k, x in (v.metrics or {}).items() if isinstance(x, int | float) and not isinstance(x, bool)}
        shown = {k: numeric[k] for k in _METRIC_LABELS if k in numeric}
        if v.name in _UNLABELLED:
            # Grouping and outlier models have no right answer to be tested against. Their counts are shown only
            # when asked for by name, and never described as test results.
            shown = dict(list(numeric.items())[:6]) if model else {}
        rows += [{"model": v.name.replace("_", " "), "algorithm": v.algorithm, "measure": _METRIC_LABELS.get(k, k),
                  "value": round(float(x), 3), "version": v.version} for k, x in shown.items()]
    if not rows:
        return failure("unavailable", "No test results", "No active model has recorded test results yet.")
    versions = [v for v in versions if v.name.replace("_", " ") in {r["model"] for r in rows}]
    unlabelled = model in _UNLABELLED
    baselines = []
    outcome = next((v for v in versions if v.name == "match_outcome"), None)
    if outcome:
        baselines = [b for b in (outcome.report or {}).get("baselines", []) if isinstance(b, dict)]
        rows += [{"model": "match outcome", "algorithm": f"baseline: {b.get('name')}", "measure": _METRIC_LABELS[k],
                  "value": round(float(b[k]), 3)} for b in baselines for k in ("log_loss", "accuracy") if b.get(k) is not None]
    return ToolResult(
        title=f"Figures recorded for the {model.replace('_', ' ')} model" if unlabelled else "Test results of the active models",
        detail=f"Metrics of the active version of {join_words([v.name.replace('_', ' ') for v in versions])}, "
               + ("recorded when it was fitted. It finds groups or outliers without known answers, so these are not test results."
                  if unlabelled else "measured on data that was not used for training."),
        rows=rows, link="/explainability", notes=[as_of()] if outcome else [],
        facts={"versions": [{"name": v.name, "algorithm": v.algorithm, "version": v.version, "metrics": v.metrics}
                            for v in versions], "baselines": baselines},
    )
