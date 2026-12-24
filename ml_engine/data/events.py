"""Turn one raw StatsBomb match (events + lineups) into compact, analysis-ready records.

Pure functions only: no database or network access, so they are cheap to test.
"""

from __future__ import annotations

import gzip
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from shared.db.models import STAT_COLUMNS

PITCH_LENGTH, PITCH_WIDTH = 120.0, 80.0
GRID_X, GRID_Y = 12, 8
GOAL = (120.0, 40.0)

ON_TARGET = {"Goal", "Saved", "Saved to Post"}
TOUCH_EVENTS = {
    "Pass", "Ball Receipt*", "Carry", "Shot", "Dribble", "Ball Recovery", "Interception",
    "Clearance", "Block", "Miscontrol", "Duel",
}
DEFENSIVE_PPDA = {"Duel", "Interception", "Foul Committed", "Block"}


def position_group(position: str) -> str:
    if position == "Goalkeeper":
        return "GK"
    if "Back" in position:
        return "DF"
    if "Midfield" in position:
        return "MF"
    return "FW"  # wings, strikers, centre forwards


def load_gz(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def _clock_minutes(value: str) -> float:
    parts = [float(p) for p in value.split(":")]
    if len(parts) == 3:  # hh:mm:ss
        return parts[0] * 60 + parts[1] + parts[2] / 60
    return parts[0] + parts[1] / 60


def _seconds(event: dict) -> float:
    hours, minutes, seconds = event["timestamp"].split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def distance_to_goal(x: float, y: float) -> float:
    return math.hypot(GOAL[0] - x, GOAL[1] - y)


def is_progressive(start: list[float], end: list[float]) -> bool:
    """Moves the ball at least 25% closer to goal and ends beyond the defensive 40%."""
    before, after = distance_to_goal(*start[:2]), distance_to_goal(*end[:2])
    return end[0] >= 48 and before > 0 and after <= 0.75 * before


def in_box(x: float, y: float) -> bool:
    return x >= 102 and 18 <= y <= 62


def grid_cell(x: float, y: float) -> tuple[int, int]:
    col = min(GRID_X - 1, max(0, int(x / PITCH_LENGTH * GRID_X)))
    row = min(GRID_Y - 1, max(0, int(y / PITCH_WIDTH * GRID_Y)))
    return col, row


def empty_grid() -> list[list[int]]:
    return [[0] * GRID_Y for _ in range(GRID_X)]


def _point_in_triangle(p, a, b, c) -> bool:
    def cross(o, u, v):
        return (u[0] - o[0]) * (v[1] - o[1]) - (u[1] - o[1]) * (v[0] - o[0])

    d1, d2, d3 = cross(a, b, p), cross(b, c, p), cross(c, a, p)
    return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))


def shot_context(shot: dict, location: list[float]) -> tuple[int | None, float | None]:
    """Opponents between the ball and the goal mouth, and distance from ball to goalkeeper."""
    frame = shot.get("freeze_frame")
    if not frame:
        return None, None
    ball = (location[0], location[1])
    defenders, keeper = 0, None
    for person in frame:
        if person["teammate"]:
            continue
        spot = person["location"]
        if person["position"]["name"] == "Goalkeeper":
            keeper = math.hypot(spot[0] - ball[0], spot[1] - ball[1])
        elif _point_in_triangle(spot, ball, (120, 36), (120, 44)):
            defenders += 1
    return defenders, keeper


def clean_name(name: str) -> str:
    """Some names in the source carry an SQL-escaped apostrophe (N''Golo) or stray white space."""
    return " ".join(name.replace("''", "'").split())


def match_label(info: dict, key: str) -> str | None:
    """The name of the stadium or referee, if the source gives one."""
    name = (info.get(key) or {}).get("name")
    return clean_name(name) if name else None


def _minutes_from_lineups(lineups: list[dict], match_end: float) -> dict[int, dict]:
    out = {}
    for team in lineups:
        for person in team["lineup"]:
            spells = person["positions"]
            if not spells:
                continue
            by_position: Counter = Counter()
            for spell in spells:
                start = _clock_minutes(spell["from"])
                end = _clock_minutes(spell["to"]) if spell["to"] else match_end
                by_position[spell["position"]] += max(0.0, end - start)
            minutes = min(sum(by_position.values()), match_end)
            out[person["player_id"]] = {
                "team_sb_id": team["team_id"],
                "name": clean_name(person["player_name"]),
                "short_name": clean_name(person.get("player_nickname") or person["player_name"]),
                "country": (person.get("country") or {}).get("name"),
                "minutes": round(minutes, 2),
                "position": by_position.most_common(1)[0][0],
                "started": spells[0]["start_reason"] == "Starting XI",
            }
    return out


def _possession_share(events: list[dict]) -> dict[int, float]:
    """Share of match time in possession, from first to last event of each possession chain."""
    spans: dict[tuple[int, int], list] = {}
    for event in events:
        if "possession" not in event or event["type"]["name"] in {"Half Start", "Half End", "Starting XI"}:
            continue
        key = (event["period"], event["possession"])
        now = _seconds(event)
        span = spans.setdefault(key, [now, now, event["possession_team"]["id"]])
        span[0], span[1] = min(span[0], now), max(span[1], now)
    totals: Counter = Counter()
    for start, end, team in spans.values():
        totals[team] += end - start
    whole = sum(totals.values()) or 1.0
    return {team: 100 * value / whole for team, value in totals.items()}


def process_match(events: list[dict], lineups: list[dict]) -> dict:
    teams = [t["team_id"] for t in lineups]
    other = {teams[0]: teams[1], teams[1]: teams[0]}
    match_end = max((e["minute"] + e["second"] / 60 for e in events if e["period"] <= 2), default=90.0)
    people = _minutes_from_lineups(lineups, match_end)

    stats: dict[int, Counter] = defaultdict(Counter)
    grids: dict[int, list] = defaultdict(empty_grid)
    team_grid = {t: empty_grid() for t in teams}
    shots: list[dict] = []
    pass_xg = {e["shot"]["key_pass_id"]: e["shot"]["statsbomb_xg"]
               for e in events if e["type"]["name"] == "Shot" and e["shot"].get("key_pass_id")}
    formation: dict[int, str] = {}
    first_sub: dict[int, tuple] = {}
    keepers = {pid: p["team_sb_id"] for pid, p in people.items() if p["position"] == "Goalkeeper"}
    current_keeper: dict[int, int] = {}
    ppda_passes: Counter = Counter()
    ppda_actions: Counter = Counter()
    corners: Counter = Counter()

    for event in events:
        kind = event["type"]["name"]
        team = event["team"]["id"]
        if kind == "Starting XI":
            formation[team] = "-".join(str(event["tactics"]["formation"]))
            for slot in event["tactics"]["lineup"]:
                if slot["position"]["name"] == "Goalkeeper":
                    current_keeper[team] = slot["player"]["id"]
            continue
        if kind == "Substitution":
            first_sub.setdefault(team, (event["period"], _seconds(event)))
            incoming = event["substitution"]["replacement"]["id"]
            if incoming in keepers and event["player"]["id"] == current_keeper.get(team):
                current_keeper[team] = incoming
        if kind == "Own Goal Against":
            keeper = current_keeper.get(team)
            if keeper:
                stats[keeper]["goals_conceded"] += 1
        if "player" not in event or event["period"] > 4:
            continue
        pid = event["player"]["id"]
        s = stats[pid]
        loc = event.get("location")

        if loc and kind in TOUCH_EVENTS:
            col, row = grid_cell(*loc[:2])
            grids[pid][col][row] += 1
            team_grid[team][col][row] += 1
            if kind not in {"Ball Receipt*", "Carry"}:  # avoid double counting one touch
                s["touches"] += 1
                s["touches_in_box"] += in_box(*loc[:2])
        if loc and kind in DEFENSIVE_PPDA and loc[0] >= 48:
            ppda_actions[team] += 1

        if kind == "Pass":
            detail = event["pass"]
            end = detail["end_location"]
            complete = "outcome" not in detail
            restart = detail.get("type", {}).get("name") in {"Throw-in", "Goal Kick", "Kick Off", "Corner"}
            s["passes"] += 1
            corners[team] += detail.get("type", {}).get("name") == "Corner"
            s["passes_completed"] += complete
            if loc[0] <= 72:
                ppda_passes[team] += 1
            if detail["length"] >= 35:
                s["long_balls"] += 1
                s["long_balls_completed"] += complete
            if detail.get("cross"):
                s["crosses"] += 1
                s["crosses_completed"] += complete
            if complete:
                s["progressive_passes"] += (not restart) and is_progressive(loc, end)
                s["passes_final_third"] += loc[0] < 80 <= end[0]
                s["passes_into_box"] += in_box(*end) and not in_box(*loc[:2])
                s["through_balls"] += detail.get("technique", {}).get("name") == "Through Ball" or bool(detail.get("through_ball"))
            if detail.get("goal_assist"):
                s["assists"] += 1
            if detail.get("goal_assist") or detail.get("shot_assist"):
                s["key_passes"] += 1
                s["xa"] += pass_xg.get(event["id"], 0.0)
        elif kind == "Carry":
            end = event["carry"]["end_location"]
            length = math.hypot(end[0] - loc[0], end[1] - loc[1])
            s["carries"] += 1
            s["carry_distance"] += length
            s["progressive_carries"] += length >= 5 and is_progressive(loc, end)
        elif kind == "Shot":
            shot = event["shot"]
            outcome = shot["outcome"]["name"]
            penalty = shot["type"]["name"] == "Penalty"
            goal = outcome == "Goal"
            xg = shot["statsbomb_xg"]
            s["shots"] += 1
            s["shots_on_target"] += outcome in ON_TARGET
            s["goals"] += goal
            s["np_goals"] += goal and not penalty
            s["xg"] += xg
            s["npxg"] += 0.0 if penalty else xg
            keeper = current_keeper.get(other[team])
            if keeper and outcome in ON_TARGET:
                stats[keeper]["shots_on_target_faced"] += 1
                stats[keeper]["xg_faced"] += xg
                stats[keeper]["goals_conceded"] += goal
                stats[keeper]["saves"] += not goal
            cone, keeper_distance = shot_context(shot, loc)
            shots.append({
                "id": event["id"], "team_sb_id": team, "player_id": pid,
                "key_pass_id": shot.get("key_pass_id"),
                "period": event["period"], "minute": event["minute"], "second": event["second"],
                "x": loc[0], "y": loc[1], "xg": xg, "outcome": outcome, "is_goal": goal,
                "body_part": shot["body_part"]["name"], "technique": shot["technique"]["name"],
                "shot_type": shot["type"]["name"], "play_pattern": event["play_pattern"]["name"],
                "under_pressure": bool(event.get("under_pressure")),
                "first_time": bool(shot.get("first_time")), "one_on_one": bool(shot.get("one_on_one")),
                "defenders_in_cone": cone, "keeper_distance": keeper_distance,
            })
        elif kind == "Dribble":
            s["dribbles"] += 1
            s["dribbles_completed"] += event["dribble"]["outcome"]["name"] == "Complete"
        elif kind == "Duel":
            duel = event["duel"]
            if duel["type"]["name"] == "Tackle":
                s["tackles"] += 1
                s["tackles_won"] += duel.get("outcome", {}).get("name") in {
                    "Won", "Success", "Success In Play", "Success Out"}
            else:
                s["aerials_lost"] += 1
        elif kind == "Interception":
            s["interceptions"] += 1
        elif kind == "Block":
            s["blocks"] += 1
        elif kind == "Clearance":
            s["clearances"] += 1
        elif kind == "Pressure":
            s["pressures"] += 1
            s["counterpressures"] += bool(event.get("counterpress"))
        elif kind == "Ball Recovery":
            s["ball_recoveries"] += not event.get("ball_recovery", {}).get("recovery_failure", False)
        elif kind == "Foul Committed":
            s["fouls_committed"] += 1
            _card(s, event.get("foul_committed", {}))
        elif kind == "Bad Behaviour":
            _card(s, event.get("bad_behaviour", {}))
        elif kind == "Foul Won":
            s["fouls_won"] += 1
        elif kind == "Dispossessed":
            s["dispossessed"] += 1
        elif kind == "Miscontrol":
            s["miscontrols"] += 1
        for key in ("pass", "shot", "clearance", "miscontrol"):
            if event.get(key, {}).get("aerial_won"):
                s["aerials_won"] += 1

    passer = {e["id"]: e["player"]["id"] for e in events if e["type"]["name"] == "Pass"}
    for shot in shots:
        shot["assist_player_id"] = passer.get(shot.pop("key_pass_id"))

    players = [
        {"player_id": pid, **person, "grid": grids[pid],
         "stats": {c: round(float(stats[pid][c]), 5) for c in STAT_COLUMNS}}
        for pid, person in people.items()
    ]
    share = _possession_share(events)
    summary = {}
    for team in teams:
        mine = [p for p in players if p["team_sb_id"] == team]
        passes = sum(p["stats"]["passes"] for p in mine)
        done = sum(p["stats"]["passes_completed"] for p in mine)
        actions = ppda_actions[team]
        summary[team] = {
            "formation": formation.get(team), "possession": round(share.get(team, 0.0), 2),
            "xg": round(sum(s["xg"] for s in shots if s["team_sb_id"] == team and s["period"] <= 4), 4),
            "passes": int(passes), "pass_accuracy": round(100 * done / passes, 2) if passes else 0.0,
            "pressures": int(sum(p["stats"]["pressures"] for p in mine)),
            "shots": int(sum(p["stats"]["shots"] for p in mine)),
            "shots_on_target": int(sum(p["stats"]["shots_on_target"] for p in mine)),
            "corners": corners[team],
            "fouls": int(sum(p["stats"]["fouls_committed"] for p in mine)),
            "yellows": int(sum(p["stats"]["yellow_cards"] for p in mine)),
            "reds": int(sum(p["stats"]["red_cards"] for p in mine)),
            "ppda": round(ppda_passes[other[team]] / actions, 2) if actions else None,
            "touch_grid": team_grid[team],
            "pass_network": _pass_network(events, team, first_sub.get(team), people),
        }
    return {"players": players, "shots": shots, "teams": summary, "match_end": match_end}


def _card(stats: Counter, detail: dict) -> None:
    card = detail.get("card", {}).get("name")
    if card == "Yellow Card":
        stats["yellow_cards"] += 1
    elif card == "Second Yellow":
        stats["yellow_cards"] += 1
        stats["red_cards"] += 1
    elif card == "Red Card":
        stats["red_cards"] += 1


def _pass_network(events: list[dict], team: int, cutoff: tuple | None, people: dict) -> dict:
    """Average on-ball positions and completed passes between starters before the first change."""
    spots: dict[int, list] = defaultdict(list)
    links: Counter = Counter()
    made: Counter = Counter()
    for event in events:
        if event["type"]["name"] != "Pass" or event["team"]["id"] != team:
            continue
        if cutoff and (event["period"], _seconds(event)) >= cutoff:
            break
        detail = event["pass"]
        if "outcome" in detail or "recipient" not in detail:
            continue
        source, target = event["player"]["id"], detail["recipient"]["id"]
        spots[source].append(event["location"][:2])
        spots[target].append(detail["end_location"][:2])
        made[source] += 1
        links[tuple(sorted((source, target)))] += 1
    nodes = [
        {"player_id": pid, "name": people.get(pid, {}).get("short_name", "Unknown"),
         "x": round(sum(p[0] for p in pts) / len(pts), 2), "y": round(sum(p[1] for p in pts) / len(pts), 2),
         "passes": made[pid]}
        for pid, pts in spots.items()
    ]
    edges = [{"source": a, "target": b, "count": n} for (a, b), n in links.items() if n >= 3]
    return {"nodes": nodes, "edges": edges}
