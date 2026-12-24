from __future__ import annotations

import pytest

from shared.db import session_scope
from shared.db.models import PlayerProfile
from tests.integration.seed import (
    ARSENAL,
    DEFENDER,
    ENGLAND,
    KEEPER,
    OZIL,
    PLAYMAKER,
    SEASON_ID,
    SPAIN,
    STRIKER,
    SUBSTITUTE,
)

API = "/api/v1"


@pytest.fixture
def call(client, auth_headers):
    def send(path: str, expected: int = 200, method: str = "GET", json=None, **params):
        answer = client.request(method, API + path, headers=auth_headers, params=params, json=json)
        assert answer.status_code == expected, answer.text
        return answer.json()

    return send


@pytest.fixture
def profiles(clean_database):
    scores = {OZIL: 81.0, STRIKER: 74.0, DEFENDER: 60.0, PLAYMAKER: 66.0}
    with session_scope() as session:
        for number, (player, score) in enumerate(scores.items()):
            session.add(PlayerProfile(
                season_stats_id=SEASON_ID[player], model_version="v1", performance_score=score, score_components={},
                percentiles={}, cluster_id=number, cluster_label=f"Style {number}", pca_x=0, pca_y=0,
                hidden_value_index=50 + number, hidden_value_reasons=["Plays little"], role_probabilities={"FW": 1.0}))


def ids(page) -> list[int]:
    return [row["player_id"] for row in page["items"]]


def test_list_defaults_to_minutes_when_nothing_is_scored(call):
    page = call("/players")
    assert page["total"] == 6
    assert ids(page) == [KEEPER, DEFENDER, STRIKER, OZIL, PLAYMAKER, SUBSTITUTE]
    assert page["items"][0]["performance_score"] is None and page["items"][0]["cluster_label"] is None


def test_scores_order_the_list_with_unscored_players_last(call, profiles):
    assert ids(call("/players")) == [OZIL, STRIKER, PLAYMAKER, DEFENDER, KEEPER, SUBSTITUTE]
    assert ids(call("/players", order="asc"))[-1] == SUBSTITUTE
    assert ids(call("/players", cluster="Style 1")) == [STRIKER]
    assert ids(call("/players", cluster="0")) == [OZIL]


@pytest.mark.parametrize(("search", "expected"), [
    ("ozil", [OZIL]), ("ÖZIL", [OZIL]), ("lukasz", [DEFENDER]), ("mesut", [OZIL]), ("%", []), ("_", []), ("  ", None),
])
def test_search_ignores_accents_and_wildcards(call, search, expected):
    found = call("/players", search=search)
    assert found["total"] == 6 if expected is None else ids(found) == expected


def test_filters_combine(call):
    assert set(ids(call("/players", team_id=ARSENAL, min_minutes=2000))) == {KEEPER, STRIKER}
    assert ids(call("/players", position_group="MF")) == [OZIL]
    assert call("/players", competition_id=SPAIN)["total"] == 0


def test_sorting_and_metrics(call):
    assert ids(call("/players", sort="goals"))[0] == STRIKER
    # alphabetical whatever the language settings of the database: Ł is next to L, Ö is next to O
    assert ids(call("/players", sort="name", order="asc")) == [DEFENDER, STRIKER, OZIL, PLAYMAKER, KEEPER, SUBSTITUTE]
    page = call("/players", sort="xa_p90", metrics="shots_p90,xa_p90", min_minutes=900, page_size=2)
    assert ids(page) == [OZIL, PLAYMAKER]
    assert page["items"][0]["metrics"] == {"shots_p90": 2.0, "xa_p90": 0.4}
    second = call("/players", sort="xa_p90", min_minutes=900, page_size=2, page=2)
    assert not set(ids(second)) & set(ids(page))


@pytest.mark.parametrize("bad", [
    {"sort": "password_hash"}, {"sort": "goals; drop table users"}, {"order": "sideways"}, {"metrics": "nope"},
    {"page_size": 1000}, {"position_group": "XX"}, {"min_minutes": -1}, {"search": "x" * 81}, {"page": 0},
])
def test_invalid_filters(call, bad):
    call("/players", 422, **bad)


def test_nul_characters_do_not_crash(call):
    call("/players", 422, cluster="a\x00b")


def test_top_players(call):
    assert [p["player_id"] for p in call("/dashboard/top-players", metric="goals", limit=2)] == [STRIKER, PLAYMAKER]
    # one goal in 90 minutes would lead a per-90 table; the minutes threshold keeps it out
    leaders = call("/dashboard/top-players", metric="np_goals_p90")
    assert leaders[0]["player_id"] == PLAYMAKER
    assert SUBSTITUTE not in [p["player_id"] for p in leaders]
    call("/dashboard/top-players", 422, metric="email")
    call("/dashboard/top-players", 422, metric="name")


def test_detail_without_a_profile(call):
    player = call(f"/players/{SEASON_ID[OZIL]}")
    assert (player["name"], player["full_name"], player["performance_score"]) == ("Özil", "Mesut Özil", None)
    values = {m["key"]: m for m in player["metric_values"]}
    assert values["assists_p90"]["value"] == 0.5
    assert values["assists_p90"]["percentile"] is None
    assert player["score_components"] == [] and player["role_probabilities"] is None
    assert [s["minute"] for s in player["shots"]] == [40, 80]
    log = player["match_log"]
    assert [(m["match_id"], m["is_home"], m["result"], m["opponent"]["name"]) for m in log] == [
        (1, True, "W", "Brighton"), (7, False, "L", "Brighton")]
    assert log[0]["rating"] is not None


def test_detail_with_a_profile_uses_the_engine(call, profiles, fake_engine):
    explained = {
        "metric_values": [{"key": "xa_p90", "label": "Expected assists", "group": "Creation", "unit": "per90",
                           "value": 0.4, "percentile": 97.0}],
        "components": [{"key": "creation", "label": "Creation", "score": 90, "weight": 0.5, "contribution": 45}],
        "narrative": ["Creates a lot"], "strengths": ["Expected assists"], "weaknesses": ["Tackling"],
    }
    fake_engine("recommendation_engine", explain_score=lambda _id: explained)
    player = call(f"/players/{SEASON_ID[OZIL]}")
    assert player["performance_score"] == 81.0
    assert player["metric_values"][0]["percentile"] == 97.0
    assert player["score_explanation"] == ["Creates a lot"]
    assert (player["hidden_value_index"], player["hidden_value_reasons"]) == (50, ["Plays little"])


def test_unknown_player(call):
    call("/players/999999", 404)
    call("/players/999999/similar", 404)
    call("/players/999999/report", 404, method="POST")
    call("/players/abc", 422)


def test_compare_keeps_the_requested_order(call):
    wanted = [SEASON_ID[STRIKER], SEASON_ID[OZIL]]
    assert [p["id"] for p in call("/players/compare", ids=f"{wanted[0]},{wanted[1]}")] == wanted
    call("/players/compare", 422)
    call("/players/compare", 422, ids="1,abc")
    call("/players/compare", 422, ids=",".join(str(i) for i in range(1, 7)))
    call("/players/compare", 404, ids="999999")


def test_recommendation_routes(call, fake_engine):
    ozil, striker = SEASON_ID[OZIL], SEASON_ID[STRIKER]
    seen = {}

    def similar_players(player_id, k=10, competition_ids=None, min_minutes=900):
        seen["similar"] = (player_id, k, competition_ids)
        return [{"id": striker, "similarity": 0.9, "shared_traits": ["Shots"], "differences": ["Passing"]}]

    def rank_players(weights, filters, limit):
        seen["rank"] = (weights, filters["min_minutes"], limit)
        return [{"id": striker, "rank": 1, "score": 88.0, "contributions": []},
                {"id": ozil, "rank": 2, "score": 70.0, "contributions": []}]

    fake_engine(
        "recommendation_engine", similar_players=similar_players, rank_players=rank_players,
        hidden_value_players=lambda **_: [{"id": ozil, "index": 77.0, "reasons": ["Few minutes"]}],
        cluster_map=lambda: {
            "clusters": [{"id": 0, "label": "Creator", "position_group": "MF", "description": "d", "size": 1,
                          "defining_traits": [], "examples": [ozil]}],
            "points": [{"id": ozil, "name": "Özil", "team": "Arsenal", "position_group": "MF", "cluster_id": 0,
                        "x": 0.1, "y": 0.2, "performance_score": 80}],
            "explained_variance": [0.4, 0.2], "silhouette": 0.3, "model_version": "v1"},
    )
    similar = call(f"/players/{ozil}/similar", k=3, competition_id=ENGLAND)
    assert similar[0]["player"]["name"] == "Olivier Striker"
    assert seen["similar"] == (ozil, 3, [ENGLAND])
    ranked = call("/players/rank", method="POST", json={"weights": {"xa_p90": 2, "shots_p90": 1}, "limit": 5})
    assert [(r["rank"], r["player"]["id"]) for r in ranked] == [(1, striker), (2, ozil)]
    assert seen["rank"] == ({"xa_p90": 2, "shots_p90": 1}, 900, 5)
    assert ranked[1]["player"]["metrics"]["xa_p90"] == 0.4
    assert call("/players/hidden-value")[0]["index"] == 77.0
    assert call("/players/clusters")["clusters"][0]["examples"][0]["id"] == ozil


@pytest.mark.parametrize("weights", [{}, {"nope": 1}, {"xa_p90": 9}, {"xa_p90": 0}])
def test_rank_rejects_bad_weights(call, weights):
    call("/players/rank", 422, method="POST", json={"weights": weights})


def test_routes_answer_503_until_models_are_trained(call, fake_engine):
    from shared.registry import active_version

    def untrained(*_args, **_kwargs):
        active_version("player_clusters")  # the real registry, which has no rows here

    fake_engine("recommendation_engine", cluster_map=untrained, hidden_value_players=untrained,
                similar_players=untrained, rank_players=untrained)
    for path in ("/players/clusters", "/players/hidden-value", f"/players/{SEASON_ID[OZIL]}/similar"):
        assert "player_clusters" in call(path, 503)["detail"]
    call("/players/rank", 503, method="POST", json={"weights": {"xa_p90": 1}})
