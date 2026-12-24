"""Event processing on a small hand-made match, so that every number can be checked by eye."""

import pytest

from ml_engine.data.events import (
    clean_name,
    grid_cell,
    in_box,
    is_progressive,
    match_label,
    position_group,
    process_match,
    shot_context,
)

HOME, AWAY = 1, 2


def person(pid, name, position, start="00:00", end=None, reason="Starting XI"):
    return {"player_id": pid, "player_name": name, "player_nickname": None, "country": {"name": "X"},
            "positions": [{"position": position, "from": start, "to": end, "start_reason": reason}]}


LINEUPS = [
    {"team_id": HOME, "lineup": [
        person(10, "Keeper H", "Goalkeeper"), person(11, "Passer", "Center Midfield", end="60:00"),
        person(12, "Striker", "Center Forward"),
        person(13, "Sub", "Center Midfield", start="60:00", reason="Substitution - On (Tactical)")]},
    {"team_id": AWAY, "lineup": [person(20, "Keeper A", "Goalkeeper"), person(21, "Back", "Left Back")]},
]


def event(kind, team, pid=None, minute=1, second=0, possession=1, loc=None, period=1, **detail):
    base = {"id": f"{kind}-{team}-{pid}-{minute}-{second}", "type": {"name": kind}, "period": period,
            "minute": minute, "second": second, "timestamp": f"00:{minute % 45:02d}:{second:02d}.000",
            "possession": possession, "possession_team": {"id": team}, "team": {"id": team},
            "play_pattern": {"name": "Regular Play"}, **detail}
    if pid:
        base["player"] = {"id": pid, "name": str(pid)}
    if loc:
        base["location"] = loc
    return base


def xi(team, keeper):
    return event("Starting XI", team, minute=0, tactics={
        "formation": 442, "lineup": [{"player": {"id": keeper}, "position": {"name": "Goalkeeper"}}]})


def shot(pid, team, outcome, xg, kind="Open Play", key=None, minute=30, loc=(108, 40)):
    return event("Shot", team, pid, minute=minute, loc=list(loc), shot={
        "statsbomb_xg": xg, "outcome": {"name": outcome}, "type": {"name": kind}, "body_part": {"name": "Head"},
        "technique": {"name": "Normal"}, "key_pass_id": key})


@pytest.fixture
def match():
    assist = event("Pass", HOME, 11, minute=29, loc=[60, 40], **{"pass": {
        "end_location": [108, 40], "length": 48.0, "recipient": {"id": 12}, "goal_assist": True}})
    events = [
        xi(HOME, 10), xi(AWAY, 20), assist,
        shot(12, HOME, "Goal", 0.4, key=assist["id"]),
        shot(12, HOME, "Saved", 0.1, minute=35),
        shot(12, HOME, "Goal", 0.78, kind="Penalty", minute=40),
        event("Pass", HOME, 11, minute=20, loc=[30, 40], **{"pass": {
            "end_location": [35, 40], "length": 5.0, "outcome": {"name": "Incomplete"}}}),
        event("Foul Committed", AWAY, 21, minute=39, loc=[15, 40], foul_committed={"card": {"name": "Second Yellow"}}),
        event("Own Goal Against", HOME, 11, minute=41),
        event("Half End", HOME, minute=90, period=2),
    ]
    return process_match(events, LINEUPS)


def stats(match, pid):
    return next(p for p in match["players"] if p["player_id"] == pid)


def test_goals_penalties_and_xg(match):
    s = stats(match, 12)["stats"]
    assert (s["goals"], s["np_goals"], s["shots"], s["shots_on_target"]) == (2, 1, 3, 3)
    assert s["xg"] == pytest.approx(1.28) and s["npxg"] == pytest.approx(0.5)
    assert match["teams"][HOME]["xg"] == pytest.approx(1.28)


def test_assist_and_expected_assist_follow_the_key_pass(match):
    s = stats(match, 11)["stats"]
    assert (s["assists"], s["key_passes"], s["passes"], s["passes_completed"]) == (1, 1, 2, 1)
    assert s["xa"] == pytest.approx(0.4)
    assert s["passes_into_box"] == 1 and s["passes_final_third"] == 1 and s["progressive_passes"] == 1


def test_goalkeeper_is_charged_with_shots_and_own_goals(match):
    keeper = stats(match, 20)["stats"]
    assert (keeper["shots_on_target_faced"], keeper["goals_conceded"], keeper["saves"]) == (3, 2, 1)
    assert stats(match, 10)["stats"]["goals_conceded"] == 1  # own goal by a team mate


def test_second_yellow_counts_as_yellow_and_red(match):
    s = stats(match, 21)["stats"]
    assert (s["yellow_cards"], s["red_cards"]) == (1, 1)


def test_minutes_follow_lineup_spells(match):
    assert stats(match, 11)["minutes"] == 60
    assert stats(match, 13)["minutes"] == 30
    assert not stats(match, 13)["started"]


def test_assist_player_is_resolved_on_the_shot(match):
    assert match["shots"][0]["assist_player_id"] == 11
    assert "key_pass_id" not in match["shots"][0]


def test_freeze_frame_context_counts_only_blocking_opponents():
    def someone(x, y, mate=False, role="Center Back"):
        return {"location": [x, y], "teammate": mate, "position": {"name": role}}

    frame = [someone(114, 40), someone(114, 60), someone(114, 40, mate=True), someone(119, 40, role="Goalkeeper")]
    assert shot_context({"freeze_frame": frame}, [108, 40]) == (1, 11.0)
    assert shot_context({}, [108, 40]) == (None, None)


def test_geometry_helpers():
    assert is_progressive([60, 40], [90, 40]) and not is_progressive([60, 40], [65, 40])
    assert not is_progressive([10, 40], [45, 40])  # still in own part of the pitch
    assert in_box(103, 20) and not in_box(101, 40) and not in_box(110, 10)
    assert grid_cell(120, 80) == (11, 7) and grid_cell(0, 0) == (0, 0)


@pytest.mark.parametrize(("position", "group"), [
    ("Goalkeeper", "GK"), ("Left Wing Back", "DF"), ("Center Back", "DF"), ("Center Defensive Midfield", "MF"),
    ("Right Wing", "FW"), ("Center Forward", "FW"), ("Secondary Striker", "FW")])
def test_position_groups(position, group):
    assert position_group(position) == group


@pytest.mark.parametrize("raw, clean", [
    ("N''Golo Kanté", "N'Golo Kanté"), ("Daniel Arnaud N''Di\t", "Daniel Arnaud N'Di"), ("John O'Shea", "John O'Shea")])
def test_names_lose_the_escapes_of_the_source(raw, clean):
    assert clean_name(raw) == clean


def test_stadium_and_referee_names_are_cleaned_too():
    info = {"stadium": {"id": 1, "name": "Stadio Renato Dall''Ara"}, "referee": None}
    assert match_label(info, "stadium") == "Stadio Renato Dall'Ara"
    assert match_label(info, "referee") is None and match_label({}, "stadium") is None
