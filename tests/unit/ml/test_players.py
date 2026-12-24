import json

import numpy as np
import pandas as pd
import pytest

from backend.schemas.api import ClusterMap, MetricInfo
from ml_engine.metrics_catalogue import GROUPS, METRIC_BY_KEY, METRIC_KEYS, METRICS, metric_frame
from recommendation_engine import config, service
from recommendation_engine.scoring import hidden_value, percentile_against, percentile_frame, rank, team_strength
from recommendation_engine.styles import StyleScaler, add_style_features, assign, choose_k, fit_styles, label_clusters


@pytest.fixture(scope="module")
def book(season_stats):
    bundle, report = fit_styles(add_style_features(metric_frame(season_stats)))
    return service.build_book(season_stats, bundle, "test", report)


# ------------------------------------------------------------------ catalogue
def test_catalogue_is_consistent():
    assert len(METRIC_BY_KEY) == len(METRICS) and 28 <= len(METRICS) <= 45
    for metric in METRICS:
        MetricInfo(**metric.to_dict())
        assert metric.group in GROUPS and metric.unit in {"per90", "percent", "total"}
        assert metric.key.endswith("_p90") == (metric.unit == "per90")
        assert metric.key.endswith("_pct") == (metric.unit == "percent")


def test_config_only_uses_known_metrics():
    for _, weights in config.COMPONENTS.values():
        assert set(weights) <= set(METRIC_KEYS) and sum(weights.values()) == pytest.approx(1)
    for weights in config.ROLE_WEIGHTS.values():
        assert set(weights) <= set(config.COMPONENTS) and sum(weights.values()) == pytest.approx(1)
    assert sum(config.EXPOSURE_WEIGHTS.values()) == pytest.approx(1)
    known = set(METRIC_KEYS) | set(config.EXTRA_STYLE_LABELS)
    for group, features in config.STYLE_FEATURES.items():
        assert set(features) <= known
        for label, _, rule in config.STYLES[group]:
            assert set(rule) <= set(features) and len(label) <= 60
        assert len(config.STYLES[group]) >= config.CLUSTER_RANGE[group][1]


def test_metric_values_by_hand(season_stats):
    row = season_stats.iloc[[60]].assign(minutes=1800.0, shots=40, shots_on_target=10, npxg=4.0)
    out = metric_frame(row).iloc[0]
    assert out["shots_p90"] == pytest.approx(2.0)
    assert out["npxg_p90"] == pytest.approx(0.2)
    assert out["shot_accuracy_pct"] == pytest.approx(25.0)
    assert out.name == row["id"].iloc[0]


def test_small_denominators_give_null(season_stats):
    row = season_stats.iloc[[60]].assign(shots=9, shots_on_target=3, minutes=0.0)
    out = metric_frame(row).iloc[0]
    assert np.isnan(out["shot_accuracy_pct"]) and np.isnan(out["shots_p90"])


def test_outfield_players_have_no_goalkeeping_numbers(season_stats):
    out = metric_frame(season_stats)
    assert out.loc[out["position_group"] != "GK", ["saves_p90", "goals_prevented_p90"]].isna().all().all()
    assert out.loc[out["position_group"] == "GK", "saves_p90"].notna().all()


# ------------------------------------------------------------------ percentiles and ranking
def test_percentiles_by_hand():
    np.testing.assert_allclose(percentile_against(np.array([1.0, 2, 2, 3, np.nan]), np.array([2.0, 0, 9, np.nan])),
                               [50, 0, 100, np.nan])


def test_lower_is_better_metrics_are_turned_round(season_stats):
    frame = metric_frame(season_stats)
    pct = percentile_frame(frame)
    forwards = frame[(frame["position_group"] == "FW") & (frame["minutes"] >= 900)]
    assert pct.at[forwards["turnovers_p90"].idxmin(), "turnovers_p90"] > 90
    assert pct.at[forwards["shots_p90"].idxmax(), "shots_p90"] > 90


def test_ranking_maths():
    frame = pd.DataFrame({"x": range(3)}, index=[11, 12, 13])
    pct = pd.DataFrame(np.nan, index=frame.index, columns=METRIC_KEYS)
    pct["npxg_p90"], pct["xa_p90"] = [90.0, 50.0, 10.0], [10.0, 50.0, np.nan]
    out = rank(frame, pct, {"npxg_p90": 3, "xa_p90": -1}, 10)
    assert [r["id"] for r in out] == [11, 12, 13]
    assert out[0]["score"] == pytest.approx((3 * 90 + 1 * 90) / 4)
    assert out[2]["score"] == pytest.approx(10.0)  # the null metric is left out, not counted as zero
    for row in out:
        assert sum(c["contribution"] for c in row["contributions"]) == pytest.approx(row["score"], abs=0.1)


def test_ranking_rejects_bad_weights(book):
    with pytest.raises(ValueError, match="Unknown metric"):
        service.rank_in(book, {"charisma": 1})
    with pytest.raises(ValueError, match="at least one"):
        service.rank_in(book, {"xa_p90": 0})


def test_ranking_filters(book):
    out = service.rank_in(book, {"xa_p90": 2, "passes_p90": 1}, {"position_groups": ["MF"], "competition_ids": [1],
                                                               "min_minutes": 1500, "max_minutes": 3000}, 100)
    rows = book.frame.loc[[r["id"] for r in out]]
    assert len(rows) and (rows["position_group"] == "MF").all() and (rows["competition_id"] == 1).all()
    assert rows["minutes"].between(1500, 3000).all()
    assert [r["rank"] for r in out] == list(range(1, len(out) + 1))


# ------------------------------------------------------------------ similarity
def test_similarity_is_symmetric_and_excludes_the_player(book):
    ids = book.vectors["MF"].index[:12]
    table = {i: {r["id"]: r["similarity"] for r in service.similar_in(book, i, k=100)} for i in ids}
    for a in ids:
        assert a not in table[a]
        for b in ids:
            if a != b:
                assert table[a][b] == pytest.approx(table[b][a])
        assert all(0 <= s <= 1 for s in table[a].values())
        assert {book.frame.at[i, "position_group"] for i in table[a]} == {"MF"}


def test_identical_twin_is_the_closest_player(season_stats):
    original = season_stats[season_stats["position_group"] == "FW"].iloc[10]
    twin = pd.DataFrame([{**original.to_dict(), "id": 999, "player_id": 9999}])
    stats = pd.concat([season_stats, twin], ignore_index=True)
    bundle, report = fit_styles(add_style_features(metric_frame(stats)))
    out = service.similar_in(service.build_book(stats, bundle, "t", report), int(original["id"]), k=3)
    assert out[0]["id"] == 999 and out[0]["similarity"] == pytest.approx(1.0)
    assert out[0]["differences"] == []


def test_similarity_filters_and_unknown_ids(book):
    player = int(book.vectors["DF"].index[0])
    out = service.similar_in(book, player, k=50, competition_ids=[2], min_minutes=2000)
    rows = book.frame.loc[[r["id"] for r in out]]
    assert (rows["competition_id"] == 2).all() and (rows["minutes"] >= 2000).all()
    with pytest.raises(LookupError):
        service.similar_in(book, 123456)
    short = int(book.frame.index[book.frame["minutes"] < 900][0])
    assert service.similar_in(book, short) == []


# ------------------------------------------------------------------ scores, styles, hidden value
def test_score_is_the_sum_of_its_contributions(book):
    for player in book.scores.index[::17]:
        out = service.explain_in(book, int(player))
        assert 0 <= out["score"] <= 100
        assert sum(c["contribution"] for c in out["components"]) == pytest.approx(out["score"], abs=0.5)
        assert sum(c["weight"] for c in out["components"]) == pytest.approx(1, abs=0.01)
        assert len(out["metric_values"]) == len(METRICS)
        json.dumps(out, allow_nan=False)


def test_players_below_the_threshold_get_no_score(book):
    short = int(book.frame.index[book.frame["minutes"] < 900][0])
    out = service.explain_in(book, short)
    assert out["score"] is None and "900" in out["narrative"][0]
    assert all(m["percentile"] is None for m in out["metric_values"])


def test_clusters_cover_everyone_with_unique_labels(book):
    for group, parts in book.bundle["groups"].items():
        labels = [c["label"] for c in parts["clusters"]]
        assert len(labels) == len(set(labels))
        members = book.styles[book.frame.loc[book.styles.index, "position_group"] == group]
        assert set(members["cluster_id"]) <= {c["id"] for c in parts["clusters"]}
    assert book.styles["cluster_label"].notna().all()
    again = assign(book.bundle, book.frame.loc[book.styles.index])
    assert (again["cluster_id"] == book.styles["cluster_id"]).all()


def test_labels_follow_the_centres_not_the_cluster_ids():
    features = config.STYLE_FEATURES["FW"]
    striker = {f: 0.0 for f in features} | {"touches_in_box_p90": 2, "shots_p90": 2, "wide_share": -1}
    target = {f: 0.0 for f in features} | {"aerials_won_p90": 3, "dribbles_completed_p90": -1}
    forward = [label for label, _ in label_clusters(pd.DataFrame([striker, target]), "FW")]
    backward = [label for label, _ in label_clusters(pd.DataFrame([target, striker]), "FW")]
    assert forward == ["Penalty-box striker", "Target forward"] and backward == forward[::-1]


def test_choose_k_finds_obvious_groups():
    rng = np.random.default_rng(0)
    z = np.vstack([rng.normal(c, 0.15, (60, 4)) for c in (-3, 0, 3)])
    k, trials = choose_k(z, (2, 3))
    assert k == 3
    assert trials[1]["stability"] > 0.95 and trials[1]["silhouette"] > trials[0]["silhouette"]


def test_choose_k_rejects_splits_that_do_not_repeat():
    """Detail is only added while the clustering is reproducible: pure noise keeps few clusters."""
    z = np.random.default_rng(0).normal(size=(150, 6))
    k, trials = choose_k(z, (2, 8))
    assert k < 8
    assert next(t for t in trials if t["k"] == 8)["stability"] < 0.65


def test_scaler_limits_outliers():
    frame = pd.DataFrame({"passes_p90": [*np.linspace(0, 1, 99), 1000.0]})
    assert StyleScaler(["passes_p90"]).fit(frame).transform(frame)["passes_p90"].max() < 3


def test_hidden_value_needs_output_and_low_exposure(season_stats, matches):
    frame = metric_frame(season_stats)
    fixtures = matches.assign(season="2015/2016")
    out = hidden_value(frame, percentile_frame(frame), team_strength(fixtures))
    assert len(out) == (season_stats["minutes"] >= 900).sum()
    assert out["index"].between(0, 100).all()
    np.testing.assert_allclose(out["index"], np.sqrt(out["underlying"] * (100 - out["exposure"])), atol=0.06)


def test_cluster_map_follows_the_contract(book, monkeypatch):
    monkeypatch.setattr(service, "_current", lambda: book)
    out = service.cluster_map()
    ids = {p["id"] for p in out["points"]}
    assert all(set(c["examples"]) <= ids for c in out["clusters"])
    assert sum(c["size"] for c in out["clusters"]) == len(out["points"])
    ClusterMap(**{**out, "clusters": [{**c, "examples": []} for c in out["clusters"]]})
