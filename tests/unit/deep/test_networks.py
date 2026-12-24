"""Deep learning data preparation, networks and scoring, without the database or trained weights."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest
import torch

from deep_learning.autoencoders import detect
from deep_learning.autoencoders.features import ACTIVE, GROUPS, KEYS, GroupScaler, group_index, per_90
from deep_learning.autoencoders.model import PlayerAutoencoder
from deep_learning.autoencoders.train import band_of, rebuild, reference_quantiles, row_errors
from deep_learning.cnn.dataset import GRID, ROLES, augment, features, parse_grid, player_folds, role_of
from deep_learning.cnn.model import RoleCNN, mirrored_probabilities
from deep_learning.cnn.predict import _as_dicts
from deep_learning.common import fit, load_artifact, save_artifact, seed_everything
from deep_learning.lstm.dataset import (
    CONTEXT_FEATURES,
    MAX_SEQUENCE,
    STEP_FEATURES,
    Scaler,
    SequenceData,
    build_history,
    build_sequences,
    split_masks,
)
from deep_learning.lstm.model import FormSequenceModel

STEP = {name: i for i, name in enumerate(STEP_FEATURES)}


# ------------------------------------------------------------------ form sequences ---
def league(rounds: int = 12, seasons=("2015/2016", "2016/2017"), seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows, number = [], 0
    for season in seasons:
        day = dt.date(int(season[:4]), 8, 10)
        for turn in range(rounds):
            order = rng.permutation([1, 2, 3, 4])
            for home, away in (order[:2], order[2:]):
                goals = rng.poisson((1.5, 1.1))
                number += 1
                rows.append({"id": number, "competition_id": 1, "season": season, "date": day + dt.timedelta(days=7 * turn),
                             "home_team_id": int(home), "away_team_id": int(away), "home_goals": goals[0], "away_goals": goals[1],
                             "home_goals_ht": 0 if turn % 2 else np.nan, "away_goals_ht": 0 if turn % 2 else np.nan,
                             "result": "HDA"[(goals[0] == goals[1]) + 2 * (goals[0] < goals[1])]})
    return pd.DataFrame(rows)


def same(a: SequenceData, b: SequenceData, mask) -> bool:
    return all(np.array_equal(getattr(a, k)[mask], getattr(b, k)[mask]) for k in ("home", "away", "context"))


def test_a_result_never_reaches_the_inputs_of_its_own_day_or_earlier():
    matches = league()
    data = build_sequences(matches)
    day = matches["date"].unique()[15]
    changed = matches.copy()
    today = changed["date"] == day
    changed.loc[today, ["home_goals", "away_goals", "result"]] = [9, 0, "H"]
    after = build_sequences(changed)
    until = (matches["date"] <= day).to_numpy()
    assert same(data, after, until)
    assert not same(data, after, ~until)  # later matches do see it


def test_sequences_hold_the_latest_matches_last():
    matches = league()
    data = build_sequences(matches)
    last = matches.iloc[-1]
    before = matches[(matches["date"] < last["date"]) & ((matches["home_team_id"] == last["home_team_id"])
                                                         | (matches["away_team_id"] == last["home_team_id"]))]
    steps = data.home[-1]
    present = steps[:, STEP["present"]]
    assert present.sum() == min(MAX_SEQUENCE, len(before)) and (np.diff(present) >= 0).all()
    newest = before.iloc[-1]
    at_home = newest["home_team_id"] == last["home_team_id"]
    assert steps[-1, STEP["goals_for"]] == newest["home_goals" if at_home else "away_goals"]
    assert steps[-1, STEP["days_ago"]] == (last["date"] - newest["date"]).days
    assert (np.diff(steps[present > 0, STEP["days_ago"]]) <= 0).all()


def test_serving_builds_the_same_inputs_as_training():
    matches = league()
    data, last = build_sequences(matches), matches.iloc[-1]
    history = build_history(matches[matches["date"] < last["date"]])
    home, away, context = history.describe(last["home_team_id"], last["away_team_id"], 1, last["season"], last["date"])
    assert np.array_equal(home, data.home[-1]) and np.array_equal(away, data.away[-1])
    assert np.array_equal(context, data.context[-1])


def test_unknown_team_starts_empty_and_padding_stays_zero():
    matches = league()
    home, _, context = build_history(matches).describe(99, 1, 1, "2016/2017", None)
    assert not home.any() and context[CONTEXT_FEATURES.index("home_history")] == 0
    data = build_sequences(matches)
    scaler = Scaler.from_dict(Scaler.fit(data).to_dict())
    scaled = scaler.steps(data.home)
    assert not scaled[data.home[:, :, STEP["present"]] == 0].any()
    real = np.concatenate([scaler.steps(data.home), scaler.steps(data.away)])
    real = real[real[:, :, STEP["present"]] > 0]
    assert real[:, STEP["goals_for"]].mean() == pytest.approx(0, abs=1e-4)
    assert real[:, STEP["goals_for"]].std() == pytest.approx(1, abs=1e-3)


def test_test_seasons_come_after_validation_and_training():
    seasons = np.array([f"{year}/{year + 1}" for year in range(2011, 2027)])
    masks = split_masks(seasons)
    assert (sum(mask.astype(int) for mask in masks.values()) == 1).all()
    assert max(seasons[masks["train"]]) < min(seasons[masks["validation"]])
    assert max(seasons[masks["validation"]]) < min(seasons[masks["test"]])


@pytest.mark.parametrize("cell", ["lstm", "gru"])
def test_form_network_reads_both_sides_with_one_encoder(cell):
    seed_everything(0)
    model = FormSequenceModel(cell, leagues=5).eval()
    home, away = torch.randn(4, MAX_SEQUENCE, len(STEP_FEATURES)), torch.randn(4, MAX_SEQUENCE, len(STEP_FEATURES))
    context, league_id = torch.randn(4, len(CONTEXT_FEATURES)), torch.tensor([0, 1, 4, 5])  # 5: unseen league
    scores = model(home, away, context, league_id)
    assert scores.shape == (4, 3) and torch.isfinite(scores).all()
    assert not torch.allclose(scores, model(away, home, context, league_id))
    # an earlier match matters too, not only the latest one
    changed = home.clone()
    changed[:, 5] += 3
    assert not torch.allclose(model.encode(home), model.encode(changed))


# ---------------------------------------------------------------------- role network ---
@pytest.mark.parametrize("position, role", [
    ("Goalkeeper", "Goalkeeper"), ("Left Center Back", "Centre back"), ("Right Wing Back", "Full back"),
    ("Left Back", "Full back"), ("Center Defensive Midfield", "Defensive midfield"), ("Left Center Midfield", "Central midfield"),
    ("Center Attacking Midfield", "Attacking midfield"), ("Right Wing", "Winger"), ("Left Midfield", "Winger"),
    ("Right Center Forward", "Striker"), ("Secondary Striker", "Striker")])
def test_positions_map_to_roles(position, role):
    assert ROLES[role_of(position)] == role


def test_unknown_position_is_an_error():
    with pytest.raises(ValueError):
        role_of("Coach")


def random_grids(n: int) -> np.ndarray:
    grids = np.random.default_rng(2).random((n, *GRID))
    return grids / grids.sum(axis=(1, 2), keepdims=True)


def test_touch_grids_are_checked():
    assert parse_grid(np.ones(GRID).tolist()).sum() == pytest.approx(1)
    assert parse_grid(None) is None and parse_grid(np.zeros(GRID)) is None
    for bad in (np.ones((8, 12)), -np.ones(GRID), np.full(GRID, np.nan)):
        with pytest.raises(ValueError):
            parse_grid(bad)


def test_new_versions_of_a_map_are_still_maps():
    grids = random_grids(40)
    new = augment(grids, np.full(40, 5000.0), np.random.default_rng(0))
    assert new.sum(axis=(1, 2)) == pytest.approx(np.ones(40)) and (new >= 0).all()
    straight, swapped = np.abs(new - grids).sum(axis=(1, 2)), np.abs(new - grids[:, :, ::-1]).sum(axis=(1, 2))
    assert (straight < swapped).any() and (swapped < straight).any()


def test_a_player_is_never_in_training_and_test():
    rng = np.random.default_rng(0)
    players = rng.integers(0, 80, 300)
    roles = players % len(ROLES)
    folds = player_folds(roles, players)
    assert set(folds) == set(range(5))
    assert all(len(set(folds[players == p])) == 1 for p in set(players))


def test_the_side_of_the_pitch_does_not_change_the_role():
    seed_everything(0)
    model = RoleCNN().eval()
    maps = torch.from_numpy(features(random_grids(6)))
    with torch.inference_mode():
        a, b = mirrored_probabilities(model, maps), mirrored_probabilities(model, maps.flip(2))
    assert torch.allclose(a, b, atol=1e-6) and torch.allclose(a.sum(1), torch.ones(6), atol=1e-6)
    for row in _as_dicts(a.double().numpy(), list(ROLES)):
        assert list(row) == list(ROLES) and round(sum(row.values()), 4) == 1


# ----------------------------------------------------------------- player autoencoder ---
def appearances(n: int = 400) -> pd.DataFrame:
    """Two linked skills per player: whoever shoots more also touches the ball more in the box."""
    rng = np.random.default_rng(4)
    level = rng.gamma(4, 0.5, n)
    frame = pd.DataFrame({key: rng.poisson(2, n) for key in KEYS})
    frame["shots"], frame["touches_in_box"] = np.round(level * 2), np.round(level * 4)
    frame["passes"], frame["touches"] = rng.poisson(40, n), rng.poisson(60, n)
    frame["minutes"], frame["position_group"] = 90.0, rng.choice(GROUPS, n)
    return frame


@pytest.fixture(scope="module")
def autoencoder():
    frame = appearances()
    rates, groups = per_90(frame), group_index(frame)
    scaler = GroupScaler.fit(rates, groups)
    z = scaler.transform(rates, groups)
    seed_everything(0)
    config = {"hidden": 32, "bottleneck": 6, "noise": 0.1}
    model = PlayerAutoencoder(**config)
    optimiser = torch.optim.Adam(model.parameters(), lr=3e-3)
    x, g = torch.from_numpy(z), torch.from_numpy(groups)

    def epoch(_: int) -> float:
        optimiser.zero_grad()
        loss = ((model(x, g) - x) ** 2).mean()
        loss.backward()
        optimiser.step()
        return loss.item()

    history = fit(model, epoch, lambda: ((model(x, g) - x) ** 2).mean().item(), epochs=150, patience=150)["history"]
    assert history[-1]["val_loss"] < 0.8 * history[0]["val_loss"]  # it does learn
    errors = row_errors(z, rebuild(model, z, groups), groups)
    return detect.LoadedAutoencoder({
        "features": KEYS, "scaler": scaler.to_dict(), "config": config, "state_dict": model.state_dict(),
        "quantiles": reference_quantiles(errors, band_of(groups, frame["minutes"].to_numpy()))})


def test_an_extreme_match_ranks_first_and_names_the_reason(autoencoder):
    frame = appearances()
    frame.loc[7, ["position_group", "aerials_won"]] = ["FW", 60]
    scored = detect._score(frame, autoencoder)
    assert scored["score"].between(0, 1).all()
    assert scored["error"].idxmax() == 7 and scored.loc[7, "score"] == 1
    driver = scored.loc[7, "drivers"][0]
    assert driver["feature"] == "aerials_won" and driver["value"] == 60 and driver["typical"] < 4


def test_short_appearances_get_no_score(autoencoder):
    frame = appearances(20)
    frame.loc[:4, "minutes"] = 30.0
    scored = detect._score(frame, autoencoder)
    assert scored["score"].isna().tolist() == [True] * 5 + [False] * 15


def test_statistics_of_the_other_kind_of_player_are_ignored(autoencoder):
    frame = appearances(30)
    frame["position_group"] = "FW"
    changed = frame.assign(saves=50, goals_conceded=20)
    assert np.array_equal(detect._score(frame, autoencoder)["error"], detect._score(changed, autoencoder)["error"])
    assert ACTIVE[GROUPS.index("GK")][KEYS.index("saves")] and not ACTIVE[GROUPS.index("GK")][KEYS.index("shots")]


@pytest.mark.parametrize("feature, z, direction", [
    ("goals", 5, "exceptional"), ("miscontrols", 5, "poor"), ("clearances", 5, "unusual_profile")])
def test_kind_of_outlier_and_its_sentence(feature, z, direction):
    row = pd.Series({"passes": 30, "touches": 50, "minutes": 90.0})
    drivers = [{"feature": feature, "label": "Label per 90", "value": 4.0, "typical": 0.3, "z": z}]
    assert detect.direction_of(drivers, row) == direction
    text = detect._summary("A. Player", "FW", row, drivers, direction)
    assert text.startswith("A. Player, 90 minutes: ") and ". Label per 90 4 (typical for forwards: 0.3)." in text


def test_no_touches_in_a_long_match_is_a_data_problem():
    row = pd.Series({"passes": 0, "touches": 0, "minutes": 90.0})
    assert detect.direction_of([], row) == "data_quality"
    assert "gap in the recorded events" in detect._summary("A. Player", "MF", row, [], "data_quality")


def test_a_model_with_other_features_is_refused():
    with pytest.raises(RuntimeError, match="Train it again"):
        detect.LoadedAutoencoder({"features": ["goals"]})


# --------------------------------------------------------------------------- shared ---
def test_training_stops_early_and_keeps_the_best_weights():
    model = torch.nn.Linear(1, 1, bias=False)
    losses = iter([3.0, 1.0, 2.0, 2.5, 9.0])

    def epoch(number: int) -> float:
        with torch.no_grad():
            model.weight.fill_(float(number))
        return 0.0

    outcome = fit(model, epoch, lambda: next(losses), epochs=50, patience=2)
    assert outcome["best_epoch"] == 2 and outcome["epochs_run"] == 4
    assert model.weight.item() == 2.0


def test_artifacts_load_without_running_code(tmp_path):
    path = tmp_path / "model.pt"
    save_artifact({"config": {"width": 24}, "state": {"w": torch.ones(2)}}, path)
    assert load_artifact(path)["config"] == {"width": 24}
    torch.save(dt.date(2020, 1, 1), path)  # any pickled object that is not plain data
    with pytest.raises(Exception, match=r"weights_only|Unsupported|WeightsUnpickler"):
        load_artifact(path)
