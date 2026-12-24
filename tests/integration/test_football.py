"""Dashboard, standings, teams and matches against numbers worked out by hand from seed.ENGLAND_NEW."""

from __future__ import annotations

import pytest

from shared.registry import ModelNotTrained
from tests.integration.seed import (
    ALAVES,
    ARSENAL,
    BRIGHTON,
    CHELSEA,
    DERBY,
    ENGLAND,
    KEEPER,
    NEW,
    OLD,
    OZIL,
    SEASON_ID,
    SPAIN,
    SUBSTITUTE,
)

API = "/api/v1"
SCOPE = {"competition_id": ENGLAND, "season": NEW}


@pytest.fixture
def get(client, auth_headers):
    def call(path: str, expected: int = 200, **params):
        answer = client.get(API + path, headers=auth_headers, params=params)
        assert answer.status_code == expected, answer.text
        return answer.json()

    return call


def test_standings_match_the_hand_computed_table(get):
    table = get("/standings", **SCOPE)
    columns = ("played", "won", "drawn", "lost", "goals_for", "goals_against", "goal_difference", "points")
    assert [(r["position"], r["team"]["id"], *(r[c] for c in columns), "".join(r["form"])) for r in table] == [
        (1, ARSENAL, 6, 4, 1, 1, 12, 3, 9, 13, "DWLWW"),
        (2, BRIGHTON, 6, 3, 1, 2, 7, 7, 0, 10, "WWWDL"),
        (3, CHELSEA, 6, 1, 3, 2, 8, 8, 0, 6, "DLDLW"),
        (4, DERBY, 6, 0, 3, 3, 5, 14, -9, 3, "LLDDL"),
    ]


def test_standings_defaults_and_errors(get):
    assert get("/standings", competition_id=ENGLAND) == get("/standings", **SCOPE)
    assert get("/standings", competition_id=ENGLAND, season="1999/2000") == []
    get("/standings", 404, competition_id=99)
    get("/standings", 422)
    get("/standings", 422, competition_id=ENGLAND, season="2015")


def test_summary_of_one_season(get):
    summary = get("/dashboard/summary", **SCOPE)
    assert summary == {
        "matches": 12, "teams": 4, "players": 6, "goals": 32, "goals_per_match": 2.667, "home_win_pct": 41.667,
        "draw_pct": 33.333, "away_win_pct": 25.0, "both_scored_pct": 50.0, "over_2_5_pct": 50.0,
        "shots_per_match": 16.0, "cards_per_match": 4.0, "xg_per_match": 2.0, "event_matches": 2,
        "data_through": "2015-09-19",
    }


def test_summary_scopes(get, client):
    everything = get("/dashboard/summary")
    assert (everything["matches"], everything["teams"]) == (48, 8)
    assert client.get(f"{API}/public/overview").json() == everything
    no_events = get("/dashboard/summary", competition_id=SPAIN)
    assert no_events["matches"] == 24
    assert no_events["shots_per_match"] is None and no_events["xg_per_match"] is None
    empty = get("/dashboard/summary", season="1999/2000")
    assert (empty["matches"], empty["goals_per_match"], empty["data_through"]) == (0, 0, None)
    get("/dashboard/summary", 404, competition_id=99)


def test_league_comparison_and_trends(get):
    rows = get("/dashboard/league-comparison", season=NEW)
    assert [r["competition"]["code"] for r in rows] == ["E0", "SP1"]
    assert rows[0]["competition"]["has_event_data"] is True
    assert (rows[0]["shot_conversion_pct"], rows[0]["corners_per_match"]) == (9.375, 10.0)
    assert rows[1]["competition"]["has_event_data"] is False
    assert rows[1]["shot_conversion_pct"] is None and rows[1]["shots_per_match"] is None

    points = get("/dashboard/trends", competition_id=ENGLAND)
    assert [(p["season"], p["matches"], p["competition"]) for p in points] == [
        (OLD, 12, "Premier League"), (NEW, 12, "Premier League")]
    assert points[1]["goals_per_match"] == 2.667
    assert len(get("/dashboard/trends")) == 4


def test_recent_matches_are_newest_first(get):
    rows = get("/dashboard/recent-matches", **SCOPE, limit=3)
    assert [r["id"] for r in rows] == [12, 11, 10]
    get("/dashboard/recent-matches", 422, limit=51)


def test_filters(get):
    filters = get("/meta/filters")
    assert filters["seasons"] == [NEW, OLD]
    assert filters["event_seasons"] == [NEW]
    assert [c["id"] for c in filters["competitions"]] == [ENGLAND, SPAIN]
    assert {"key", "label", "group", "unit", "higher_is_better", "description"} == filters["metrics"][0].keys()


def test_teams_can_be_filtered_and_searched_without_accents(get):
    assert [t["name"] for t in get("/teams")] == [
        "Alavés", "Arsenal", "Brighton", "Cádiz", "Chelsea", "Deportivo", "Derby", "Real Betis"]
    assert {t["id"] for t in get("/teams", competition_id=ENGLAND, season=NEW)} == {ARSENAL, BRIGHTON, CHELSEA, DERBY}
    assert [t["name"] for t in get("/teams", search="alaves")] == ["Alavés"]
    assert [t["name"] for t in get("/teams", search="CÁDIZ")] == ["Cádiz"]
    assert get("/teams", search="100%") == []
    assert get("/teams", season="1999/2000") == []


def test_team_detail(get):
    team = get(f"/teams/{ARSENAL}")
    assert (team["season"], team["seasons"]) == (NEW, [NEW, OLD])
    assert team["standing"]["position"] == 1
    assert team["home_record"] == {"played": 3, "won": 2, "drawn": 1, "lost": 0, "goals_for": 7, "goals_against": 1}
    assert team["away_record"] == {"played": 3, "won": 2, "drawn": 0, "lost": 1, "goals_for": 5, "goals_against": 2}
    assert team["averages"] == {"shots": 8.0, "shots_on_target": 3.5, "corners": 5.0, "fouls": 10.0, "xg": 1.0,
                                "xg_against": 1.0, "possession": 50.0}
    assert len(team["elo_history"]) == 12
    assert [m["id"] for m in team["recent_matches"]] == [11, 9, 7, 5, 3, 1]
    assert {p["player_id"] for p in team["top_players"]} == {101, 102, 103}


def test_team_detail_without_events_or_matches(get):
    team = get(f"/teams/{ALAVES}", season=OLD)
    assert set(team["averages"].values()) == {None}
    assert team["top_players"] == []
    get(f"/teams/{ALAVES}", 404, season="1999/2000")
    get("/teams/999", 404)


def test_match_list_filters_and_paging(get):
    page = get("/matches", team_id=ARSENAL, page_size=5, page=2)
    assert (page["total"], page["page"], page["page_size"], len(page["items"])) == (12, 2, 5, 5)
    assert [m["id"] for m in get("/matches", has_events=True)["items"]] == [7, 1]
    assert get("/matches", has_events=False)["total"] == 46
    assert get("/matches", page=9999)["items"] == []
    for bad in ({"page": 0}, {"page_size": 101}, {"page": 10**12}, {"team_id": -1}, {"season": "x' or 1=1"}):
        get("/matches", 422, **bad)


def test_match_detail_with_events(get):
    match = get("/matches/1")
    assert (match["result"], match["has_events"], match["stadium"]) == ("H", True, "Test Ground")
    assert match["home"]["possession"] == 60.0 and match["away"]["shots"] == 6
    assert match["home"]["formation"] == "4-3-3" and len(match["home"]["touch_grid"]) == 12
    assert [(s["minute"], s["player_name"], s["is_goal"]) for s in match["shots"]] == [
        (12, "Olivier Striker", True), (40, "Özil", True), (55, "Pascal Playmaker", False),
        (70, "Olivier Striker", False)]
    assert all(s["model_xg"] is None for s in match["shots"])  # no active model
    players = {p["player_id"]: p for p in match["players"]}
    assert players[OZIL]["player_season_id"] == SEASON_ID[OZIL]
    assert 0 <= players[KEEPER]["rating"] <= 10
    assert players[SUBSTITUTE]["rating"] is None  # ten minutes are too few to rate


def test_match_detail_uses_our_xg_when_a_model_is_active(get, fake_engine):
    fake_engine("ml_engine.prediction.xg", model_xg=lambda shots: [0.123456] * len(shots))
    assert {s["model_xg"] for s in get("/matches/1")["shots"]} == {0.1235}


def test_match_detail_without_events(get):
    match = get("/matches/2")
    assert (match["shots"], match["players"], match["home"]["xg"], match["home"]["pass_network"]) == ([], [], None, None)
    get("/matches/999999", 404)
    get("/matches/99999999999999999999", 422)  # larger than the column type
    get("/matches/abc", 422)


def test_match_summary(client, auth_headers, fake_engine):
    def match_summary(match_id):
        if match_id == 2:
            raise ModelNotTrained("Model 'match_outcome' has no active version")
        return {"title": "Report", "content": "Text", "sources": [], "provider": "grounded_fallback",
                "is_fallback": True, "generated_at": "2026-01-01T00:00:00Z"}

    fake_engine("nlp_engine.chatbot.reports", match_summary=match_summary)
    assert client.post(f"{API}/matches/1/summary", headers=auth_headers).json()["title"] == "Report"
    assert client.post(f"{API}/matches/2/summary", headers=auth_headers).status_code == 503
    assert client.post(f"{API}/matches/999/summary", headers=auth_headers).status_code == 404
