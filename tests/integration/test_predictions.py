from __future__ import annotations

import pytest
from sqlalchemy import select

from shared.db.models import ModelVersion, PredictionLog
from shared.registry import ModelNotTrained
from tests.integration.seed import ALAVES, ARSENAL, BRIGHTON, ENGLAND, SPAIN

API = "/api/v1"
FIXTURE = {"home_team_id": ARSENAL, "away_team_id": BRIGHTON}
ENGINE = "ml_engine.prediction.match"


def prediction(home, away, competition_id):
    return {
        "probabilities": {"home": 0.5, "draw": 0.3, "away": 0.2}, "expected_home_goals": 1.6,
        "expected_away_goals": 0.9, "likely_scorelines": [{"home": 1, "away": 0, "probability": 0.14}],
        "models": [{"home": 0.5, "draw": 0.3, "away": 0.2, "algorithm": "xgboost", "label": "XGBoost", "is_active": True}],
        "confidence": {"level": "moderate", "margin": 0.2, "note": "n"}, "key_features": {"elo_diff": 55.0},
        "features": {"elo_diff": 55.0, "missing": float("nan")}, "model_version": "20260101-000000",
        "data_through": "2015-09-19", "warnings": [], "seen_competition": competition_id,
    }


@pytest.fixture
def post(client, auth_headers):
    def send(path: str, body: dict, expected: int = 200) -> dict:
        answer = client.post(API + path, headers=auth_headers, json=body)
        assert answer.status_code == expected, answer.text
        return answer.json()

    return send


def test_prediction_is_enriched_and_logged(post, fake_engine, db_session, analyst):
    fake_engine(ENGINE, predict_match=prediction)
    out = post("/predictions", FIXTURE)
    assert (out["home_team"]["name"], out["competition"]["id"]) == ("Arsenal", ENGLAND)
    assert [m["id"] for m in out["form"]["home"]] == [11, 9, 7, 5, 3]
    assert [m["id"] for m in out["head_to_head"]][:2] == [7, 1]
    assert "not betting advice" in out["disclaimer"]

    log = db_session.scalars(select(PredictionLog)).one()
    assert (log.user_id, log.home_team_id, log.away_team_id) == (analyst.id, ARSENAL, BRIGHTON)
    assert log.features == {"elo_diff": 55.0, "missing": None}  # NaN is not valid JSON
    assert log.output["probabilities"]["home"] == 0.5
    assert log.latency_ms >= 0


def test_competition_defaults_to_the_home_league(post, fake_engine):
    seen = []
    fake_engine(ENGINE, predict_match=lambda h, a, c: seen.append(c) or prediction(h, a, c))
    post("/predictions", {"home_team_id": ALAVES, "away_team_id": ARSENAL})
    post("/predictions", {**FIXTURE, "competition_id": SPAIN})
    assert seen == [SPAIN, SPAIN]


def test_prediction_errors(post, fake_engine, db_session):
    fake_engine(ENGINE, predict_match=prediction)
    post("/predictions", {"home_team_id": ARSENAL, "away_team_id": ARSENAL}, 422)
    post("/predictions", {"home_team_id": ARSENAL, "away_team_id": 999}, 404)
    post("/predictions", {**FIXTURE, "competition_id": 99}, 404)
    post("/predictions", {"home_team_id": ARSENAL}, 422)

    def refuses(*_):
        raise ValueError("Not enough history")

    def untrained(*_):
        raise ModelNotTrained("Model 'match_outcome' has no active version. Run: python -m mlops.train")

    fake_engine(ENGINE, predict_match=refuses, explain_match=refuses)
    assert post("/predictions", FIXTURE, 422)["detail"] == "Not enough history"
    post("/predictions/explain", FIXTURE, 422)
    fake_engine(ENGINE, predict_match=untrained, explain_match=untrained)
    assert "mlops.train" in post("/predictions", FIXTURE, 503)["detail"]
    post("/predictions/explain", FIXTURE, 503)
    assert db_session.scalars(select(PredictionLog)).all() == []


def test_explanation(post, fake_engine):
    item = {"feature": "elo_diff", "label": "Elo gap", "value": 55.0, "contribution": 0.4}
    fake_engine(ENGINE, explain_match=lambda *_: {
        "explained_class": "home", "output_space": "log-odds", "base_value": 0.1, "shap": [item], "lime": [item],
        "agreement": 1.0, "narrative": ["n"], "limitations": [], "model_version": "v"})
    assert post("/predictions/explain", FIXTURE)["shap"][0]["label"] == "Elo gap"


METRICS = {"algorithm": "xgboost", "label": "XGBoost", "is_active": True, "log_loss": 0.98, "brier": 0.58,
           "accuracy": 0.53, "f1_macro": 0.4, "precision_macro": 0.4, "recall_macro": 0.4, "roc_auc_ovr": 0.65,
           "ece": 0.02, "cv_log_loss": None, "fit_seconds": 1.0, "per_class": {}, "confusion_matrix": [[1]],
           "calibration": []}


def test_model_comparison_comes_from_the_active_version(client, auth_headers, db_session):
    url = f"{API}/predictions/models"
    assert client.get(url, headers=auth_headers).status_code == 503
    db_session.add(ModelVersion(
        name="match_outcome", version="v7", algorithm="xgboost", task="t", metrics={}, params={}, artifact_path="x",
        data_version="d", is_active=True, report={
            "train_period": "a", "validation_period": "b", "test_period": "c", "train_rows": 10, "test_rows": 5,
            "models": [METRICS], "baselines": [], "notes": []}))
    db_session.commit()
    comparison = client.get(url, headers=auth_headers).json()
    assert (comparison["version"], comparison["models"][0]["log_loss"]) == ("v7", 0.98)
