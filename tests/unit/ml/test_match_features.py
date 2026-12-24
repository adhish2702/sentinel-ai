import datetime as dt

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from ml_engine.feature_engineering.elo import BASE, RatingParams, between_seasons, elo_change, expected_score
from ml_engine.feature_engineering.match_features import (
    FEATURE_KEYS,
    FEATURES,
    MAX_REST_DAYS,
    build_features,
    build_history,
)
from tests.unit.ml.conftest import make_match


def test_future_results_never_change_earlier_features(matches):
    before = build_features(matches)
    cut = matches["date"].iloc[len(matches) // 2]
    changed = matches.copy()
    later = changed["date"] >= cut
    changed.loc[later, ["home_goals", "away_goals"]] = [9, 0]
    changed.loc[later, ["home_goals_ht", "away_goals_ht"]] = [5, 0]
    after = build_features(changed)
    # features of the first changed day are included: they may only know earlier days
    ids = matches.loc[matches["date"] <= cut, "id"]
    assert len(ids) > 50
    assert_frame_equal(before.loc[ids], after.loc[ids])
    assert not before.drop(index=ids).equals(after.drop(index=ids))


def test_same_day_matches_do_not_inform_each_other():
    history = [make_match(i, f"2015-08-{i:02d}", 1 + i % 2, 2 - i % 2, (1, 1)) for i in range(1, 9)]
    today = [make_match(20, "2015-09-01", 1, 2, (7, 0)), make_match(21, "2015-09-01", 2, 1, (0, 0))]
    base = build_features(pd.DataFrame(history + today))
    today[0] = make_match(20, "2015-09-01", 1, 2, (0, 7))
    changed = build_features(pd.DataFrame(history + today))
    assert_frame_equal(base.loc[[20, 21]], changed.loc[[20, 21]])


def test_row_order_of_the_input_does_not_matter(matches):
    shuffled = matches.sample(frac=1, random_state=3)
    assert_frame_equal(build_features(matches), build_features(shuffled))


def test_serving_gives_the_training_features(matches):
    last = matches.iloc[-1]
    earlier = matches[matches["date"] < last["date"]]
    served = build_history(earlier).features_for(last["home_team_id"], last["away_team_id"], last["competition_id"],
                                                 last["season"], last["date"])
    trained = build_features(matches).loc[last["id"]]
    np.testing.assert_allclose([served[k] for k in FEATURE_KEYS], trained.to_numpy())


def test_form_values_by_hand():
    rows = [make_match(1, "2015-08-01", 1, 2, (2, 0), half=(1, 0)), make_match(2, "2015-08-08", 3, 1, (1, 1)),
            make_match(3, "2015-08-15", 1, 3, (0, 3), half=(0, 2)), make_match(4, "2015-08-20", 1, 2, (0, 0))]
    f = build_features(pd.DataFrame(rows)).loc[4]
    assert f["home_points_5"] == pytest.approx((3 + 1 + 0) / 3)
    assert f["home_goals_for_10"] == pytest.approx(1.0)
    assert f["home_goals_against_10"] == pytest.approx(4 / 3)
    assert f["home_half_time_diff_10"] == pytest.approx((1 + 0 - 2) / 3)
    assert f["home_clean_sheets_10"] == pytest.approx(1 / 3)
    assert f["home_rest_days"] == 5
    assert f["home_matches_30d"] == 3
    assert np.isnan(f["away_points_5"])  # one match is not form
    assert np.isnan(f["home_venue_points"])  # two home matches are not enough either
    assert f["away_rest_days"] == 19
    assert f["h2h_goal_diff"] == pytest.approx(2 / 3)  # one meeting won 2-0, pulled towards zero
    assert f["season_matches"] == 2


def test_first_match_has_neutral_ratings_and_no_form():
    f = build_features(pd.DataFrame([make_match(1, "2015-08-01", 1, 2, (2, 0))])).loc[1]
    assert f["elo_diff"] == 0 and f["home_promoted"] == 0 and np.isnan(f["home_points_10"])
    assert f["home_rest_days"] == MAX_REST_DAYS


def test_promoted_team_starts_low_and_without_old_form():
    old = [make_match(i, f"2015-09-{i:02d}", 1, 9, (3, 0), "2015/2016") for i in range(1, 6)]
    gap = [make_match(10, "2016-09-01", 1, 2, (1, 0), "2016/2017")]
    back = [make_match(20, "2017-09-01", 1, 9, (1, 0), "2017/2018")]
    f = build_features(pd.DataFrame(old + gap + back)).loc[20]
    assert f["away_promoted"] == 1 and f["home_promoted"] == 0
    assert np.isnan(f["away_points_5"]) and f["elo_diff"] > 0


def test_elo_rules():
    p = RatingParams()
    assert expected_score(0) == 0.5
    assert elo_change(1500, 1500, 1, 0, p) > 0 > elo_change(1500, 1500, 0, 1, p)
    assert elo_change(1500, 1500, 0, 0, p) < 0  # a home draw between equals costs the home side
    assert elo_change(1500, 1500, 4, 0, p) > elo_change(1500, 1500, 1, 0, p)
    assert elo_change(1400, 1700, 1, 0, p) > elo_change(1700, 1400, 1, 0, p)  # upsets pay more
    assert BASE < between_seasons(1700, p, promoted=False) < 1700
    assert between_seasons(None, p, promoted=True) == p.promoted_level


def test_ratings_are_conserved_without_newcomers():
    rows = [make_match(i, (dt.date(2015, 8, 1) + dt.timedelta(days=i)).isoformat(), 1 + i % 3, 1 + (i + 1) % 3, (i % 4, i % 3))
            for i in range(60)]
    teams = build_history(pd.DataFrame(rows)).teams
    assert sum(t.elo for t in teams.values()) == pytest.approx(3 * BASE)
    assert len(teams[1].elo_log) == sum(1 in (r["home_team_id"], r["away_team_id"]) for r in rows)


def test_feature_catalogue_is_complete():
    assert len(set(FEATURE_KEYS)) == len(FEATURES)
    assert all(f.label and f.group and f.description for f in FEATURES)
    assert not any(word in key for key in FEATURE_KEYS for word in ("odds", "bookmaker", "result"))
