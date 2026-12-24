import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from backend.schemas.api import DriftReport
from mlops import drift

PARAMS = drift.DriftParams("2017/2018", "2018/2019", "2025/2026", feature_threshold=0.1, dataset_share=0.5)


def matches(current_home_rate: float = 1.5, rows: int = 1500, seed: int = 0) -> pd.DataFrame:
    """Synthetic seasons. Only the current one can have another scoring rate."""
    rng = np.random.default_rng(seed)
    frames = []
    for year, rate in ((2017, 1.5), (2018, 1.5), (2020, 5.0), (2025, current_home_rate)):
        home, away = rng.poisson(rate, rows), rng.poisson(1.2, rows)
        frames.append(pd.DataFrame({
            "season": f"{year}/{year + 1}", "date": [date(year, 8, 1) + timedelta(days=i // 10) for i in range(rows)],
            "competition_id": 1, "home_team_id": rng.integers(1, 11, rows), "away_team_id": rng.integers(11, 21, rows),
            "home_goals": home, "away_goals": away,
            "home_goals_ht": rng.binomial(home, 0.45).astype(float), "away_goals_ht": rng.binomial(away, 0.45).astype(float),
        }))
    return pd.concat(frames, ignore_index=True).assign(id=lambda f: range(1, len(f) + 1))


def by_feature(report: dict) -> dict[str, dict]:
    return {row["feature"]: row for row in report["features"]}


def test_same_distribution_is_stable():
    report = drift.compute_report(matches(), PARAMS, with_inputs=False)
    assert report["dataset_drift"] is False and report["drifted_share"] == 0
    assert max(row["score"] for row in report["features"]) < 0.1


def test_shift_is_found_where_it_happened():
    report = drift.compute_report(matches(current_home_rate=2.6), PARAMS, with_inputs=False)
    rows = by_feature(report)
    assert rows["home_goals"]["drifted"] and rows["total_goals"]["drifted"] and rows["home_win"]["drifted"]
    assert not rows["away_goals"]["drifted"]
    assert rows["home_goals"]["current_mean"] - rows["home_goals"]["reference_mean"] == pytest.approx(1.1, abs=0.15)
    assert report["dataset_drift"] is True


def test_seasons_between_the_periods_are_ignored():
    # 2020/2021 has five home goals per match in the fixture
    rows = by_feature(drift.compute_report(matches(), PARAMS, with_inputs=False))
    assert rows["home_goals"]["reference_mean"] == pytest.approx(1.5, abs=0.1)


def test_scores_follow_the_documented_formulas():
    reference, current = np.arange(10.0), np.arange(10.0) + 2
    method, score = drift._score(reference, current)
    assert method == drift.WASSERSTEIN and score == pytest.approx(2 / reference.std())
    method, score = drift._score(np.array([0.0, 1.0]), np.array([1.0, 1.0]))
    p, q = np.array([0.5, 0.5]), np.array([0.0, 1.0])
    middle = (p + q) / 2
    divergence = 0.5 * (0.5 * np.log(0.5 / middle[0]) + 0.5 * np.log(0.5 / middle[1])) + 0.5 * np.log(1 / middle[1])
    assert method == drift.JENSEN_SHANNON and score == pytest.approx(np.sqrt(divergence))


def test_unmeasurable_feature_is_reported_as_such():
    frame = matches()
    frame.loc[frame["season"] == "2025/2026", "home_goals_ht"] = np.nan
    report = drift.compute_report(frame, PARAMS, with_inputs=False)
    row = by_feature(report)["half_time_goals"]
    assert row["score"] is None and row["current_missing"] == 1 and "not measured" in row["method"]
    assert report["drifted_share"] == 0


def test_model_inputs_are_aligned_with_the_matches():
    from ml_engine.feature_engineering.match_features import FEATURE_KEYS, build_features

    frame = matches().sample(frac=1, random_state=1).reset_index(drop=True)
    values, labels = drift.model_inputs(frame)
    expected = build_features(frame).loc[frame["id"]].reset_index(drop=True)
    pd.testing.assert_frame_equal(values, expected)
    assert list(labels) == FEATURE_KEYS
    groups = {row["group"] for row in drift.compute_report(frame, PARAMS)["features"]}
    assert groups == {drift.RESULTS, drift.INPUTS}


def test_too_few_matches_is_a_clear_error():
    with pytest.raises(ValueError, match="current period has 0 matches"):
        drift.compute_report(matches().query("season < '2025'"), PARAMS, with_inputs=False)


def test_report_is_saved_and_fits_the_api_schema(isolated_storage, monkeypatch):
    assert drift.latest_drift_report() is None
    folder = isolated_storage.parent / "data" / "processed"
    matches(current_home_rate=2.6).to_parquet(folder / "matches.parquet")
    monkeypatch.setattr(drift, "load_params", lambda: PARAMS)
    seen = []
    report = drift.run_drift_report(lambda fraction, message: seen.append(fraction))
    assert drift.latest_drift_report() == report
    parsed = DriftReport.model_validate(report)
    assert parsed.engine.startswith("scipy ") and parsed.reference_period == "2017/2018 to 2018/2019 (3,000 matches)"
    assert seen[-1] == 1.0 and seen == sorted(seen)
    page = next(drift.report_dir().glob("*.html")).read_text(encoding="utf-8")
    assert "Dataset drift detected" in page and "Home goals" in page


def test_missing_data_names_the_command(isolated_storage):
    with pytest.raises(FileNotFoundError, match=r"ml_engine\.data\.ingest"):
        drift.run_drift_report()


def test_command_line_metrics_file(tmp_path, monkeypatch, capsys):
    report = drift.compute_report(matches(), PARAMS, with_inputs=False)
    monkeypatch.setattr(drift, "run_drift_report", lambda: report)
    assert drift.main(["--metrics-file", str(tmp_path / "drift.json")]) == 0
    assert json.loads((tmp_path / "drift.json").read_text())["scores"]["home_goals"] < 0.1
    assert "dataset drift: False" in capsys.readouterr().out


def test_params_file_is_complete():
    params = drift.load_params()
    assert params.reference_from <= params.reference_to < params.current_from
    assert 0 < params.feature_threshold < 1 and 0 < params.dataset_share <= 1
