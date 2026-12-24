import numpy as np
import pandas as pd
import pytest

from ml_engine.evaluation.calibration import TemperatureScaler, VectorScaler, choose_calibrator
from ml_engine.evaluation.metrics import (
    brier_multiclass,
    expected_calibration_error,
    outcome_metrics,
    paired_bootstrap,
    reliability_points,
    whole_percentages,
)
from ml_engine.evaluation.monitoring import performance_by_month


def _sample(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    p = rng.dirichlet([3, 2, 2], n)
    y = np.array([rng.choice(3, p=row) for row in p])
    return y, p


def test_brier_limits():
    y = np.array([0, 1, 2])
    assert brier_multiclass(y, np.eye(3)) == 0
    assert brier_multiclass(y, np.roll(np.eye(3), 1, axis=1)) == 2


def test_honest_probabilities_are_well_calibrated():
    y, p = _sample()
    m = outcome_metrics(y, p)
    assert m["ece"] < 0.03
    assert np.sum(m["confusion_matrix"]) == len(y)
    assert set(m["per_class"]) == {"home", "draw", "away"}
    assert sum(point["count"] for point in m["calibration"][0]["points"]) == len(y)


def test_ece_of_constant_overconfidence():
    assert expected_calibration_error(np.zeros(100), np.full(100, 0.3)) == pytest.approx(0.3)
    assert len(reliability_points(np.zeros(100), np.linspace(0, 1, 100))) == 10


def test_calibration_repairs_overconfident_probabilities():
    y, p = _sample()
    sharp = p**2.5 / (p**2.5).sum(axis=1, keepdims=True)
    scaler = TemperatureScaler().fit(sharp, y)
    assert scaler.temperature > 1.5
    folds = np.arange(len(y)) % 2
    calibrator, held_out, comparison = choose_calibrator(sharp, y, folds)
    assert calibrator is not None
    assert min(comparison["temperature scaling"], comparison["vector scaling"]) < comparison["none"]
    np.testing.assert_allclose(held_out.sum(axis=1), 1)


def test_calibration_is_skipped_when_it_does_not_help():
    y, p = _sample()
    calibrator, held_out, _ = choose_calibrator(p, y, np.arange(len(y)) % 2)
    assert calibrator is None and held_out is p


@pytest.mark.parametrize("factory", [TemperatureScaler, VectorScaler])
def test_calibrators_return_probabilities(factory):
    y, p = _sample(500)
    out = factory().fit(p, y).transform(p)
    np.testing.assert_allclose(out.sum(axis=1), 1)
    assert (out >= 0).all()


def test_paired_bootstrap_sees_a_clear_difference():
    rng = np.random.default_rng(0)
    gain = paired_bootstrap(rng.normal(1.0, 0.1, 500), rng.normal(1.2, 0.1, 500))
    assert gain["high"] < 0 and gain["low"] < gain["difference"] < gain["high"]


def test_monthly_performance_groups_and_limits():
    frame = pd.DataFrame({"date": ["2025-01-05", "2025-01-20", "2025-02-02", "2025-03-01"], "result": ["H", "A", "D", "H"],
                          "p_home": [0.6, 0.6, 0.3, 0.5], "p_draw": [0.2, 0.2, 0.4, 0.3], "p_away": [0.2, 0.2, 0.3, 0.2],
                          "elo_home": 0.45, "elo_draw": 0.25, "elo_away": 0.30})
    points = performance_by_month(frame, months=2)
    assert [p["period"] for p in points] == ["2025-02", "2025-03"]
    january = performance_by_month(frame)[0]
    assert january["matches"] == 2 and january["accuracy"] == 0.5
    assert january["log_loss"] == pytest.approx(-(np.log(0.6) + np.log(0.2)) / 2, abs=1e-4)
    assert january["baseline_log_loss"] == pytest.approx(-(np.log(0.45) + np.log(0.30)) / 2, abs=1e-4)


@pytest.mark.parametrize("shares, expected", [
    ([0.6672, 0.2215, 0.1113], [67, 22, 11]),
    ([0.6625, 0.2215, 0.1160], [66, 22, 12]),
    ([1 / 3, 1 / 3, 1 / 3], [34, 33, 33]),
    ([1.0, 0.0, 0.0], [100, 0, 0]),
])
def test_whole_percentages_add_up_to_one_hundred(shares, expected):
    assert whole_percentages(shares) == expected
    assert sum(whole_percentages(shares)) == 100
