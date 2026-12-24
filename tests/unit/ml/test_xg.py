import numpy as np
import pandas as pd
import pytest

from ml_engine.feature_engineering.shot_features import FORBIDDEN_COLUMNS, SHOT_FEATURE_KEYS, goal_angle, shot_features


def make_shots(n: int = 600, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x, y = rng.uniform(90, 119, n), rng.uniform(20, 60, n)
    chance = np.exp(-np.hypot(120 - x, 40 - y) / 9)
    return pd.DataFrame({
        "id": [str(i) for i in range(n)], "match_id": rng.integers(0, 40, n), "assist_player_id": np.where(rng.random(n) < 0.7, 5.0, np.nan),
        "x": x, "y": y, "xg": np.clip(chance, 0.01, 0.95), "is_goal": rng.random(n) < chance, "outcome": "Saved",
        "body_part": rng.choice(["Head", "Right Foot", "Left Foot"], n), "technique": "Normal", "shot_type": "Open Play",
        "play_pattern": "Regular Play", "under_pressure": rng.random(n) < 0.3, "first_time": rng.random(n) < 0.3,
        "one_on_one": False, "defenders_in_cone": rng.integers(0, 4, n).astype(float), "keeper_distance": rng.uniform(1, 25, n)})


def test_goal_angle_geometry():
    central, wide, far = goal_angle(np.array([114.0, 114.0, 90.0]), np.array([40.0, 70.0, 40.0]))
    assert central > wide and central > far
    assert goal_angle(np.array([120.0]), np.array([40.0]))[0] == pytest.approx(180, abs=0.5)


def test_outcome_and_published_xg_are_not_inputs():
    shots = make_shots(50)
    changed = shots.assign(xg=0.99, is_goal=~shots["is_goal"], outcome="Goal")
    pd.testing.assert_frame_equal(shot_features(shots), shot_features(changed))
    assert not set(FORBIDDEN_COLUMNS) & set(SHOT_FEATURE_KEYS)


@pytest.mark.slow
def test_training_on_a_small_sample():
    from ml_engine.training.xg import fit_xg

    shots = make_shots(1500)
    bundle, metrics, report = fit_xg(shots, trials=1, folds=2)
    p = bundle["model"].predict_proba(shot_features(shots))[:, 1]
    assert ((p > 0) & (p < 1)).all()
    assert metrics["log_loss"] < report["base_rate"]["log_loss"]
    assert report["split"]["train_matches"] + report["split"]["test_matches"] == shots["match_id"].nunique()
    assert len(report["global_explanation"]["importances"]) == len(SHOT_FEATURE_KEYS)
