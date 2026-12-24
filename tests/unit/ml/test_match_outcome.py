import datetime as dt
import json
import sys
import types

import numpy as np
import pytest

from backend.schemas.api import MatchPredictionOut, ModelMetrics, PredictionExplanation
from ml_engine.feature_engineering.match_features import FEATURE_KEYS, build_history
from ml_engine.feature_engineering.state import ServingState
from ml_engine.prediction import match as serving
from ml_engine.training.estimators import CANDIDATE_BY_KEY
from ml_engine.training.match_outcome import fit_match_outcome, season_folds, split_masks
from shared.registry import ModelNotTrained
from tests.unit.ml.conftest import simulate_seasons


@pytest.fixture(scope="module")
def history():
    # weekly rounds, as in a real league: predictions assume a normal week of rest
    return simulate_seasons(2015, 2025, teams=8, leagues=2, days_between=7)


@pytest.fixture(scope="module")
def trained(history):
    chosen = [CANDIDATE_BY_KEY["logistic_regression"], CANDIDATE_BY_KEY["lightgbm"]]
    return fit_match_outcome(history, trials=1, candidates=chosen)


@pytest.fixture
def served(history, trained, monkeypatch):
    names = {int(t): {"name": f"Team {t}", "country": "A" if t < 200 else "B"} for t in history["home_team_id"].unique()}
    state = ServingState(build_history(history), names, {1: {"name": "League A", "country": "A"}, 2: {"name": "League B", "country": "B"}})
    monkeypatch.setattr(serving, "current_state", lambda: state)
    monkeypatch.setattr(serving, "_load", lambda: serving._Serving("v1", trained[0], {"low": (0.4, 10)}))
    monkeypatch.setattr(serving, "_sequence_model", lambda *_: None)
    return serving


def test_splits_are_chronological_and_disjoint(history):
    masks = split_masks(history)
    assert (np.sum(list(masks.values()), axis=0) <= 1).all()
    dates = {k: history.loc[m, "date"] for k, m in masks.items()}
    assert dates["train"].max() < dates["validation"].min() <= dates["validation"].max() < dates["test"].min()
    assert not masks["train"][(history["season"] == "2015/2016").to_numpy()].any()  # warm-up season


def test_cross_validation_only_looks_back():
    seasons = np.repeat(["2016/2017", "2017/2018", "2018/2019", "2019/2020"], 5)
    folds = season_folds(seasons)
    assert len(folds) == 2
    assert all(fit.max() < check.min() for fit, check in folds)


@pytest.mark.slow
def test_training_report_and_probabilities(history, trained):
    _bundle, metrics, report, predictions = trained
    assert sum(r["is_active"] for r in report["models"]) == 1
    for row in report["models"]:
        ModelMetrics(**row)
    active = next(r for r in report["models"] if r["is_active"])
    assert active["validation_log_loss"] == min(r["validation_log_loss"] for r in report["models"])
    assert metrics["log_loss"] < metrics["class_prior_log_loss"]
    np.testing.assert_allclose(predictions[["p_home", "p_draw", "p_away"]].sum(axis=1), 1)
    assert len(predictions) == report["test_rows"] == split_masks(history)["test"].sum()
    assert {b["name"] for b in report["baselines"]} == {"Class prior", "League outcome rates", "Elo only"}
    json.dumps(report, allow_nan=False)


@pytest.mark.slow
def test_prediction_is_consistent(served, history):
    out = served.predict_match(101, 102)
    assert sum(out["probabilities"].values()) == pytest.approx(1)
    for model in out["models"]:
        assert model["home"] + model["draw"] + model["away"] == pytest.approx(1)
    assert set(out["features"]) == set(FEATURE_KEYS)
    assert out["expected_home_goals"] > 0 and len(out["likely_scorelines"]) >= 3
    team = lambda i, c: {"id": i, "name": str(i), "country": c}  # noqa: E731
    MatchPredictionOut(**out, home_team=team(101, "A"), away_team=team(102, "A"), form={"home": [], "away": []}, head_to_head=[],
                       competition={"id": 1, "code": "A", "name": "A", "country": "A", "has_event_data": False}, disclaimer="")
    json.dumps({**out, "data_through": str(out["data_through"])}, allow_nan=False)


@pytest.mark.slow
def test_home_side_and_strength_point_the_right_way(served, history, monkeypatch):
    """Over all pairings, in mid-season: a small simulated league is too noisy to check a single pairing, and
    after its last round the season counter lies outside everything the model was fitted on."""
    middle = build_history(history[history["date"] < dt.date(2025, 10, 5)])
    state = ServingState(middle, served.current_state().teams, served.current_state().competitions)
    monkeypatch.setattr(serving, "current_state", lambda: state)
    pairs = [(h, a) for h in range(100, 108) for a in range(100, 108) if h != a]
    p = {pair: served.predict_match(*pair) for pair in pairs}
    at_home = np.mean([p[h, a]["probabilities"]["home"] for h, a in pairs])
    away = np.mean([p[h, a]["probabilities"]["away"] for h, a in pairs])
    assert at_home > away  # every team plays every other home and away, so only the venue differs
    gap = [p[pair]["key_features"]["home_elo"] - p[pair]["key_features"]["away_elo"] for pair in pairs]
    assert np.corrcoef(gap, [p[pair]["probabilities"]["home"] for pair in pairs])[0, 1] > 0.5
    assert np.corrcoef(gap, [p[pair]["probabilities"]["away"] for pair in pairs])[0, 1] < -0.5


def test_an_untrained_deep_model_is_left_out_without_importing_it(monkeypatch):
    def untrained(_name):
        raise ModelNotTrained("no active version")

    monkeypatch.setattr(serving, "active_version", untrained)
    monkeypatch.setitem(sys.modules, "deep_learning.lstm.predict", types.SimpleNamespace())  # using it would raise
    assert serving._sequence_model(1, 2) is None


@pytest.mark.slow
def test_explanation_follows_the_contract(served):
    out = served.explain_match(103, 101)
    PredictionExplanation(**out)
    sizes = [abs(c["contribution"]) for c in out["shap"]]
    assert sizes == sorted(sizes, reverse=True)
    assert 0 <= out["agreement"] <= 1 and len(out["narrative"]) >= 3
    assert "Team 10" in " ".join(out["narrative"])


@pytest.mark.slow
@pytest.mark.parametrize(("home", "away", "league", "message"), [
    (101, 101, None, "different teams"), (101, 9999, None, "Unknown team"), (101, 201, None, "different countries"),
    (101, 102, 2, "do not play in"), (101, 102, 77, "Unknown competition")])
def test_impossible_fixtures_are_rejected(served, home, away, league, message):
    with pytest.raises(ValueError, match=message):
        served.predict_match(home, away, league)


def test_only_factors_that_matter_get_a_sentence():
    values = np.array([0.16, 0.13, -0.06, -0.025, 0.09, 0.08, 0.01])
    order = list(np.argsort(-np.abs(values)))
    assert serving._worth_telling(values, order) == ([0, 1, 4], [2])
