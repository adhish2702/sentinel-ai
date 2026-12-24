import numpy as np
import pandas as pd
import pytest

from ml_engine.prediction.rating import CAPS, WEIGHTS, match_ratings, rating_components
from ml_engine.prediction.scorelines import (
    expected_goals,
    outcome_probabilities,
    reconcile,
    score_matrix,
    top_scorelines,
)


def test_score_matrix_is_a_distribution_with_the_right_means():
    matrix = score_matrix(1.6, 1.1)
    assert matrix.sum() == pytest.approx(1)
    assert expected_goals(matrix) == pytest.approx((1.6, 1.1), abs=1e-3)


def test_dixon_coles_moves_mass_to_low_draws():
    plain, corrected = score_matrix(1.4, 1.2), score_matrix(1.4, 1.2, rho=-0.1)
    assert corrected[0, 0] > plain[0, 0] and corrected[1, 1] > plain[1, 1]
    assert corrected[1, 0] < plain[1, 0]


def test_reconciled_scorelines_match_the_outcome_model():
    target = np.array([0.5, 0.3, 0.2])
    matrix = reconcile(score_matrix(1.2, 1.3), target)
    np.testing.assert_allclose(outcome_probabilities(matrix), target)
    lines = top_scorelines(matrix, 5)
    assert len(lines) == 5
    assert [s["probability"] for s in lines] == sorted((s["probability"] for s in lines), reverse=True)


def test_ratings_stay_between_zero_and_ten(player_match):
    monster = player_match.copy()
    for stat in ("goals", "np_goals", "assists", "key_passes", "tackles_won", "interceptions", "saves", "xg_faced", "xa", "npxg"):
        monster[stat] = 50
    disaster = player_match.copy()
    for stat in ("red_cards", "yellow_cards", "fouls_committed", "dispossessed", "miscontrols", "aerials_lost"):
        disaster[stat] = 50
    disaster["passes"], disaster["passes_completed"] = 200, 0
    assert match_ratings(monster).between(8, 10).all()
    assert match_ratings(disaster).between(0, 4.5).all()


def test_short_appearances_are_not_rated(player_match):
    assert match_ratings(player_match.assign(minutes=10.0)).isna().all()
    assert match_ratings(player_match.iloc[:0]).empty


def test_more_goals_help_but_cannot_exceed_the_cap(player_match):
    striker = player_match[player_match["position"] == "Center Forward"]
    ratings = [match_ratings(striker.assign(goals=g, np_goals=g)).iloc[0] for g in range(5)]
    assert ratings == sorted(ratings) and ratings[1] - ratings[0] > 0.5
    one = rating_components(striker.assign(goals=30, np_goals=30)).iloc[0]
    assert one["scoring"] <= CAPS["FW"]["scoring"]
    # going from one goal to two adds more than going from three to four
    assert ratings[2] - ratings[1] > ratings[4] - ratings[3]


def test_rating_accounts_for_minutes(player_match):
    """The same output in half the time is worth more."""
    midfielder = player_match[player_match["position"] == "Center Defensive Midfield"].assign(tackles_won=3, interceptions=3)
    assert match_ratings(midfielder.assign(minutes=45.0)).iloc[0] > match_ratings(midfielder).iloc[0]


def test_every_component_has_a_cap_for_every_group():
    assert all(set(caps) == set(WEIGHTS) for caps in CAPS.values())


def test_keeper_is_judged_on_goals_prevented(player_match):
    keeper = player_match[player_match["position"] == "Goalkeeper"].assign(shots_on_target_faced=6, xg_faced=1.5)
    good, bad = keeper.assign(saves=6), keeper.assign(saves=2, goals_conceded=4)
    assert match_ratings(good).iloc[0] > match_ratings(bad).iloc[0] + 1


def test_index_is_kept(player_match):
    frame = player_match.set_index(pd.Index([7, 5, 3, 1]))
    assert list(match_ratings(frame).index) == [7, 5, 3, 1]
