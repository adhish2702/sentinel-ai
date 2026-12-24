"""Match questions: finding a fixture and describing what happened in it."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pandas as pd
from sqlalchemy import and_, or_, select

from nlp_engine.text import join_words, short_season
from nlp_engine.tools import store
from nlp_engine.tools.base import ToolResult, failure
from nlp_engine.tools.entities import resolve_team
from nlp_engine.tools.players import coverage_note
from nlp_engine.tools.teams import day, match_row, unresolved_team
from shared.db import session_scope
from shared.db.models import STAT_COLUMNS, Match, MatchTeamAnalysis, Player, PlayerMatchStats, PlayerSeasonStats, Shot


def match_name(match: Match) -> str:
    names = store.teams()
    return f"{names[match.home_team_id].name} {match.home_goals}-{match.away_goals} {names[match.away_team_id].name}"


def find_match(team_a: str, team_b: str, season: str | None = None, dates: tuple[dt.date, dt.date] | None = None,
               score: tuple[int, int] | None = None, prefer_events: bool = False) -> ToolResult:
    """League meetings of two teams, best candidate first.

    ``score`` is read as "team_a goals, team_b goals" whoever was at home. Without a season or date the
    order is: matches with event data (if preferred), then team_a at home, then the most recent.
    """
    clubs = []
    for name in (team_a, team_b):
        found = resolve_team(name)
        if not found.match:
            return unresolved_team(name, found)
        clubs.append(found.match)
    a, b = clubs
    if a.id == b.id:
        return failure("not_found", "The same team twice", "Name two different teams.")
    a_home = and_(Match.home_team_id == a.id, Match.away_team_id == b.id)
    b_home = and_(Match.home_team_id == b.id, Match.away_team_id == a.id)
    query = select(Match).where(or_(a_home, b_home))
    scope = ""
    if season:
        query, scope = query.where(Match.season == season), f" in {short_season(season)}"
    if dates:
        query = query.where(Match.date.between(*dates))
        scope = f" on {day(dates[0])}" if dates[0] == dates[1] else f" between {day(dates[0])} and {day(dates[1])}"
    if score:
        x, y = score
        query = query.where(or_(and_(a_home, Match.home_goals == x, Match.away_goals == y),
                                and_(b_home, Match.home_goals == y, Match.away_goals == x)))
        scope += f" with the score {a.name} {x}-{y} {b.name}"
    with session_scope() as session:
        matches = list(session.scalars(query))
    if not matches:
        return failure("not_found", f"No {a.name} vs {b.name} match found",
                       f"No league match between {a.name} and {b.name}{scope} is in the data. Cups and European "
                       "matches are not included.")
    matches.sort(key=lambda m: (prefer_events and m.statsbomb_id is not None, m.home_team_id == a.id, m.date), reverse=True)
    if not prefer_events:
        matches.sort(key=lambda m: m.date, reverse=True)
    return ToolResult(
        title=f"{a.name} vs {b.name}{scope}", detail=f"{len(matches)} league meetings of {a.name} and {b.name}{scope}.",
        rows=[{"match_id": m.id, **match_row(m), "event_data": m.statsbomb_id is not None} for m in matches[:12]],
        link=f"/matches/{matches[0].id}", facts={"matches": matches, "a": a, "b": b},
    )


def _players(match_id: int) -> pd.DataFrame:
    """Every appearance with its 0-10 rating, best first."""
    from ml_engine.prediction.rating import match_ratings

    stats = PlayerMatchStats
    query = (
        select(stats.player_id, stats.match_id, stats.team_id, stats.position, stats.started, stats.minutes,
               *(getattr(stats, c) for c in STAT_COLUMNS), Player.short_name.label("name"), Player.position_group,
               PlayerSeasonStats.id.label("season_id"))
        .join(Player, Player.id == stats.player_id)
        .join(Match, Match.id == stats.match_id)
        .outerjoin(PlayerSeasonStats, and_(
            PlayerSeasonStats.player_id == stats.player_id, PlayerSeasonStats.season == Match.season,
            PlayerSeasonStats.competition_id == Match.competition_id))
        .where(stats.match_id == match_id)
    )
    with session_scope() as session:
        frame = pd.DataFrame(session.execute(query).mappings().all())
    if frame.empty:
        return frame
    frame["rating"] = match_ratings(frame)
    return frame.sort_values(["rating", "minutes"], ascending=False, na_position="last")


def _goals(match: Match) -> list[dict[str, Any]]:
    query = (
        select(Shot.minute, Shot.team_id, Shot.shot_type, Shot.xg, Shot.assist_player_id, Player.short_name.label("scorer"))
        .join(Player, Player.id == Shot.player_id)
        .where(Shot.match_id == match.id, Shot.is_goal, Shot.period <= 4).order_by(Shot.period, Shot.minute, Shot.second)
    )
    with session_scope() as session:
        rows = session.execute(query).all()
        ids = {r.assist_player_id for r in rows if r.assist_player_id}
        assists = {i: name for i, name in session.execute(select(Player.id, Player.short_name).where(Player.id.in_(ids)))}
    return [{
        "minute": r.minute + 1, "team": store.teams()[r.team_id].name, "team_id": r.team_id, "scorer": r.scorer,
        "assist": assists.get(r.assist_player_id), "penalty": r.shot_type == "Penalty", "xg": round(r.xg, 2),
    } for r in rows]


def reasons(player: dict[str, Any]) -> str:
    """What stands out in one appearance: "2 goals, 1 assist, 4 key passes"."""
    parts = []
    for key, singular, plural_form, minimum in (
        ("goals", "goal", "goals", 1), ("assists", "assist", "assists", 1), ("key_passes", "key pass", "key passes", 2),
        ("dribbles_completed", "successful dribble", "successful dribbles", 3), ("saves", "save", "saves", 2),
        ("tackles_won", "tackle won", "tackles won", 2), ("interceptions", "interception", "interceptions", 2),
        ("clearances", "clearance", "clearances", 5), ("progressive_passes", "progressive pass", "progressive passes", 6),
    ):
        count = int(player.get(key) or 0)
        if count >= minimum:
            parts.append(f"{count} {singular if count == 1 else plural_form}")
    if float(player.get("xg") or 0) >= 0.3 and not player.get("goals"):
        parts.append(f"{float(player['xg']):.2f} xG")
    return ", ".join(parts[:4])


def match_facts(match_id: int, best: int = 5) -> list[ToolResult]:
    """Result, team statistics and goals; plus the best performers when event data exists."""
    with session_scope() as session:
        match = session.get(Match, match_id)
        analysis = {a.team_id: a for a in session.scalars(
            select(MatchTeamAnalysis).where(MatchTeamAnalysis.match_id == match_id))}
    if match is None:
        return [failure("not_found", f"No match {match_id}", f"There is no match with id {match_id}.")]
    names = store.teams()
    home, away = names[match.home_team_id], names[match.away_team_id]
    league = store.competitions()[match.competition_id].name
    has_events = match.statsbomb_id is not None
    rows = [{"measure": "Goals", home.name: match.home_goals, away.name: match.away_goals}]
    if match.home_goals_ht is not None:
        rows.append({"measure": "Goals at half-time", home.name: match.home_goals_ht, away.name: match.away_goals_ht})
    pairs = [("Expected goals (xG)", match.home_xg, match.away_xg, 2), ("Possession %", match.home_possession, match.away_possession, 0),
             ("Shots", match.home_shots, match.away_shots, 0),
             ("Shots on target", match.home_shots_on_target, match.away_shots_on_target, 0),
             ("Corners", match.home_corners, match.away_corners, 0), ("Fouls", match.home_fouls, match.away_fouls, 0),
             ("Yellow cards", match.home_yellows, match.away_yellows, 0), ("Red cards", match.home_reds, match.away_reds, 0)]
    if match.home_team_id in analysis and match.away_team_id in analysis:
        h, a = analysis[match.home_team_id], analysis[match.away_team_id]
        pairs += [("Passes", h.passes, a.passes, 0), ("Pass accuracy %", h.pass_accuracy, a.pass_accuracy, 0),
                  ("Pressures", h.pressures, a.pressures, 0), ("PPDA", h.ppda, a.ppda, 1)]
    stats = {}
    for label, x, y, digits in pairs:
        if x is not None and y is not None:
            stats[label] = (round(x, digits) if digits else round(x), round(y, digits) if digits else round(y))
            rows.append({"measure": label, home.name: stats[label][0], away.name: stats[label][1]})
    if match.home_team_id in analysis and match.away_team_id in analysis:
        shapes = analysis[match.home_team_id].formation, analysis[match.away_team_id].formation
        if all(shapes):
            stats["Formation"] = shapes
            rows.append({"measure": "Formation", home.name: shapes[0], away.name: shapes[1]})
    goals = _goals(match) if has_events else []
    notes = []
    if not has_events:
        notes.append(f"Only the result is known for this match: no shots, xG or player data. {coverage_note()}")
    own_goals = match.home_goals + match.away_goals - len(goals)
    if has_events and own_goals > 0:
        notes.append(f"{own_goals} of the goals {'was an own goal' if own_goals == 1 else 'were own goals'}, "
                     "which the shot data does not list.")
    result = ToolResult(
        title=f"{match_name(match)}, {day(match.date)}",
        detail=f"{league} {short_season(match.season)}, {day(match.date)}"
               f"{', ' + match.stadium if match.stadium else ''}: {match_name(match)}."
               + (" Goals: " + "; ".join(goal_phrase(g) for g in goals) + "." if goals else ""),
        rows=rows, link=f"/matches/{match.id}", notes=notes,
        facts={"match": match, "home": home, "away": away, "league": league, "season": short_season(match.season),
               "stats": stats, "goals": goals, "own_goals": own_goals if has_events else 0, "has_events": has_events},
    )
    if not has_events:
        return [result]
    frame = _players(match.id)
    frame = frame[frame["rating"].notna()].head(max(1, min(best, 30)))  # short appearances have no rating
    players = [{**row, "team": names[row["team_id"]].name} for row in frame.to_dict("records")]
    ranking = ToolResult(
        title=f"Best performers, {match_name(match)}",
        detail="Players ranked by match rating (0-10), a fixed weighted formula over the event statistics of the match.",
        rows=[{"player": p["name"], "team": p["team"], "position": p["position"],
               "rating": round(float(p["rating"]), 1), "minutes": round(float(p["minutes"])),
               "goals": int(p["goals"]), "assists": int(p["assists"]), "xg": round(float(p["xg"]), 2),
               "xa": round(float(p["xa"]), 2), "stands_out": reasons(p)} for p in players],
        link=f"/matches/{match.id}", facts={"players": players},
    )
    return [result, ranking]


def goal_phrase(goal: dict[str, Any]) -> str:
    extra = [f"assist {goal['assist']}"] if goal["assist"] else []
    if goal["penalty"]:
        extra.insert(0, "penalty")
    return f"{goal['scorer']} {goal['minute']}'{' (' + ', '.join(extra) + ')' if extra else ''} for {goal['team']}"


def scorers_phrase(goals: list[dict[str, Any]], team_id: int) -> str:
    """"Luis Suárez (11', 74') and Neymar (39')"."""
    minutes: dict[str, list[str]] = {}
    for g in goals:
        if g["team_id"] == team_id:
            minutes.setdefault(g["scorer"], []).append(f"{g['minute']}'{' pen.' if g['penalty'] else ''}")
    return join_words([f"{scorer} ({', '.join(times)})" for scorer, times in minutes.items()])
