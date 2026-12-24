import numpy as np
import pandas as pd
import pytest

from ml_engine.anomaly.detect import (
    RobustScaler,
    detect_matches,
    detect_player_matches,
    fit_forest,
    prepare_player_rows,
    score_forest,
)
from shared.db.models import FLOAT_STATS, STAT_COLUMNS


@pytest.fixture(scope="module")
def tables():
    rng = np.random.default_rng(0)
    matches = pd.DataFrame({"id": range(60), "home_team_id": 1, "away_team_id": 2, "home_team": "Reds", "away_team": "Blues",
                            "date": pd.Timestamp("2016-01-09").date(), "statsbomb_id": range(60)})
    ranges = {"goals": (0, 4), "shots": (6, 20), "shots_on_target": (2, 6), "corners": (2, 9), "fouls": (8, 18),
              "yellows": (0, 4), "reds": (0, 1)}
    for side in ("home", "away"):
        for stat, (low, high) in ranges.items():
            matches[f"{side}_{stat}"] = rng.integers(low, high, 60)
        matches[f"{side}_xg"] = rng.uniform(0.5, 2, 60)
    matches["home_possession"] = rng.uniform(40, 60, 60)
    matches["away_possession"] = 100 - matches["home_possession"]
    matches.loc[5, ["home_goals", "home_xg", "home_shots", "home_shots_on_target"]] = [11, 7.5, 45, 25]
    rows = []
    for match in range(60):
        for player, position in ((1, "Center Forward"), (2, "Right Center Back")):
            row = {"player_id": player, "match_id": match, "team_id": 1 + match % 2, "position": position, "minutes": 90.0}
            row |= {c: float(rng.uniform(0, 0.3)) if c in FLOAT_STATS else int(rng.poisson(2)) for c in STAT_COLUMNS}
            rows.append(row | {"passes": 40, "passes_completed": 30, "touches": 55, "shots": 3, "shots_on_target": 1})
    stats = pd.DataFrame(rows)
    stats.loc[0, ["goals", "np_goals", "assists", "npxg", "xa", "shots", "shots_on_target"]] = [6, 6, 4, 4.5, 3.0, 14, 9]
    stats.loc[2, "minutes"] = 20.0
    return stats, matches


def test_the_planted_player_match_is_found(tables):
    stats, matches = tables
    rows = prepare_player_rows(stats, pd.Series({1: "Ada", 2: "Bo"}), matches)
    assert (rows["minutes"] >= 45).all() and len(rows) == len(stats) - 1
    _, found, report = detect_player_matches(rows, "v")
    top = max((r for r in found if r["player_id"] == 1), key=lambda r: r["score"])
    assert top["match_id"] == 0 and top["direction"] == "exceptional"
    assert "Ada for Reds" in top["summary"] or "Ada for Blues" in top["summary"]
    assert all(0 <= r["score"] <= 1 and r["drivers"] for r in found) and set(report) == {"FW", "DF"}


def test_the_planted_match_is_found(tables):
    _, found, _ = detect_matches(tables[1], "v")
    assert found[0]["match_id"] == 5 and found[0]["direction"] == "exceptional" and found[0]["player_id"] is None


def test_summaries_never_hint_at_wrongdoing(tables):
    stats, matches = tables
    _, players, _ = detect_player_matches(prepare_player_rows(stats, pd.Series({1: "Ada", 2: "Bo"}), matches), "v")
    text = " ".join(r["summary"] for r in players + detect_matches(matches, "v")[1]).lower()
    assert not any(word in text for word in ("suspicious", "fix", "corrupt", "cheat", "manipulat", "fraud", "doping"))


def test_scaler_survives_constant_columns():
    frame = pd.DataFrame({"a": [0.0] * 20, "b": np.arange(20.0)})
    z = RobustScaler().fit(frame).transform(frame)
    assert np.isfinite(z.to_numpy()).all()


def test_forest_scores_outliers_higher():
    rng = np.random.default_rng(0)
    frame = pd.DataFrame(rng.normal(5, 1, (300, 3)), columns=list("abc"))
    frame.loc[0] = [40, 40, 40]
    score, z = score_forest(fit_forest(frame), frame)
    assert score.idxmax() == 0 and z.loc[0].abs().min() > 3
