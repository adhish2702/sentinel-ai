"""Team questions: league tables, form, seasons and head-to-head. Results cover every loaded season."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from typing import Any

from sqlalchemy import and_, or_, select

from nlp_engine.text import join_words, short_season, the_league
from nlp_engine.tools import store
from nlp_engine.tools.base import ToolResult, failure
from nlp_engine.tools.entities import Resolution, find_competition, resolve_team
from nlp_engine.tools.store import TeamInfo
from shared.db import session_scope
from shared.db.models import Match

TABLE_NOTE = "Computed from results: point deductions and head-to-head tie-breaks are not applied."


def day(date: dt.date) -> str:
    return f"{date.day} {date:%B %Y}"


def as_of() -> str:
    """Freshness statement for anything called "recent" or "current"."""
    last = store.data_through()
    return f"Results are loaded up to {day(last)}." if last else "No results are loaded."


def unresolved_team(name: str, found: Resolution[TeamInfo]) -> ToolResult:
    if found.candidates:
        names = [t.name for t in found.candidates[:5]]
        return failure("ambiguous", f"Several teams match '{name}'", f"'{name}' could be {join_words(names, 'or')}.", names)
    leagues = join_words([c.name for c in store.competitions().values()])
    return failure("not_found", f"No team called '{name}'",
                   f"There is no team called '{name}' in the data, which covers clubs of the {leagues}.")


def match_row(match: Match) -> dict[str, Any]:
    names = store.teams()
    return {
        "date": match.date.isoformat(), "home": names[match.home_team_id].name,
        "score": f"{match.home_goals}-{match.away_goals}", "away": names[match.away_team_id].name,
        "league": store.competitions()[match.competition_id].name, "season": short_season(match.season),
    }


def _record(team_id: int, matches: Iterable[Match]) -> dict[str, Any]:
    out = {"played": 0, "won": 0, "drawn": 0, "lost": 0, "goals_for": 0, "goals_against": 0, "clean_sheets": 0}
    letters = []
    for m in matches:
        home = m.home_team_id == team_id
        scored, conceded = (m.home_goals, m.away_goals) if home else (m.away_goals, m.home_goals)
        letter = "W" if scored > conceded else "L" if scored < conceded else "D"
        letters.append(letter)
        out["played"] += 1
        out[{"W": "won", "D": "drawn", "L": "lost"}[letter]] += 1
        out["goals_for"] += scored
        out["goals_against"] += conceded
        out["clean_sheets"] += conceded == 0
    out["points"] = 3 * out["won"] + out["drawn"]
    out["points_per_game"] = round(out["points"] / out["played"], 2) if out["played"] else None
    out["goal_difference"] = out["goals_for"] - out["goals_against"]
    out["letters"] = letters
    return out


def _team_matches(team_id: int, *, season: str | None = None, limit: int | None = None) -> list[Match]:
    """Newest first."""
    query = select(Match).where(or_(Match.home_team_id == team_id, Match.away_team_id == team_id))
    if season:
        query = query.where(Match.season == season)
    query = query.order_by(Match.date.desc(), Match.id.desc())
    with session_scope() as session:
        return list(session.scalars(query.limit(limit) if limit else query))


def league_table(competition_id: int, season: str) -> list[dict[str, Any]]:
    """Rows sorted by points, goal difference and goals scored, each with ``team_id``."""
    with session_scope() as session:
        matches = list(session.scalars(select(Match).where(
            Match.competition_id == competition_id, Match.season == season).order_by(Match.date, Match.id)))
    played: dict[int, list[Match]] = {}
    for m in matches:
        played.setdefault(m.home_team_id, []).append(m)
        played.setdefault(m.away_team_id, []).append(m)
    table = [{"team_id": team_id, "team": store.teams()[team_id].name, **_record(team_id, ms)}
             for team_id, ms in played.items()]
    table.sort(key=lambda r: (-r["points"], -r["goal_difference"], -r["goals_for"], r["team"]))
    for position, row in enumerate(table, start=1):
        row["position"] = position
    return table


def _league_season(competition_id: int, season: str) -> store.LeagueSeason | None:
    return next((s for s in store.league_seasons() if s.competition_id == competition_id and s.season == season), None)


def season_state(competition_id: int, season: str, teams: int) -> tuple[bool, str | None]:
    """(finished, caveat). A past season can be incomplete: France stopped 2019/20 early."""
    loaded = _league_season(competition_id, season)
    expected = teams * (teams - 1)
    if not loaded or loaded.matches >= expected:
        return True, None
    if season == store.seasons()[-1]:
        return False, f"The season is in progress: {loaded.matches} of {expected} matches are loaded, up to {day(loaded.last_date)}."
    return True, f"Only {loaded.matches} of {expected} matches of this season are in the data."


def standings(competition: str, season: str | None = None) -> ToolResult:
    """League table of one season, the latest by default."""
    league = find_competition(competition)
    if not league:
        return failure("not_found", f"Unknown competition '{competition}'",
                       f"Leagues in the data: {join_words([c.name for c in store.competitions().values()])}.")
    available = [s.season for s in store.league_seasons() if s.competition_id == league.id]
    season = season or available[-1]
    if season not in available:
        return failure("not_found", f"No {league.name} {short_season(season)}",
                       f"{league.name} results run from {short_season(available[0])} to {short_season(available[-1])}.")
    table = league_table(league.id, season)
    finished, caveat = season_state(league.id, season, len(table))
    notes = [n for n in (caveat, TABLE_NOTE) if n]
    if len(table) > 1 and table[0]["points"] == table[1]["points"]:
        notes.insert(0, f"{table[0]['team']} and {table[1]['team']} are level on points; the order uses goal difference.")
    return ToolResult(
        title=f"{league.name} table {short_season(season)}",
        detail=f"League table of {the_league(league.name)} {short_season(season)}, computed from "
               f"{sum(r['played'] for r in table) // 2} matches. {table[0]['team']} are "
               f"{table[0]['points'] - table[1]['points']} points ahead of {table[1]['team']}.",
        rows=[{"position": r["position"], "team": r["team"], "played": r["played"], "won": r["won"], "drawn": r["drawn"],
               "lost": r["lost"], "goals_for": r["goals_for"], "goals_against": r["goals_against"],
               "goal_difference": r["goal_difference"], "points": r["points"]} for r in table],
        link=f"/teams/{table[0]['team_id']}", notes=notes,
        facts={"league": league.name, "season": short_season(season), "table": table, "finished": finished},
    )


def _place(team_id: int, season: str, competition_id: int) -> dict[str, Any] | None:
    table = league_table(competition_id, season)
    return next(({**r, "teams": len(table)} for r in table if r["team_id"] == team_id), None)


def team_form(team: str, last: int = 10) -> ToolResult:
    """The latest league matches of one team."""
    found = resolve_team(team)
    if not found.match:
        return unresolved_team(team, found)
    club = found.match
    matches = _team_matches(club.id, limit=max(1, min(last, 38)))
    if not matches:
        return failure("not_found", f"No matches for {club.name}", f"No league matches of {club.name} are loaded.")
    record = _record(club.id, reversed(matches))
    latest = matches[0]
    place = _place(club.id, latest.season, latest.competition_id)
    notes = [as_of()]
    if latest.season != store.seasons()[-1]:
        notes.append(f"{club.name} last played in a covered league in {short_season(latest.season)}, so this is old form.")
    return ToolResult(
        title=f"{club.name}, last {len(matches)} league matches",
        detail=f"The last {len(matches)} league matches of {club.name}, {day(matches[-1].date)} to {day(latest.date)}: "
               f"{record['won']} won, {record['drawn']} drawn, {record['lost']} lost, "
               f"{record['goals_for']} goals for and {record['goals_against']} against, "
               f"{record['points']} points ({record['points_per_game']} per game).",
        rows=[match_row(m) for m in matches], link=f"/teams/{club.id}", notes=notes,
        facts={"team": club, "record": record, "place": place, "season": short_season(latest.season),
               "league": store.competitions()[latest.competition_id].name, "matches": matches},
    )


def _latest_elo(team_id: int) -> float | None:
    from ml_engine.feature_engineering.elo import elo_history

    history = elo_history(team_id)
    return history[-1]["elo"] if history else None


def compare_teams(team_a: str, team_b: str, last: int = 10) -> ToolResult:
    """Recent form of two teams side by side."""
    forms = []
    for name in (team_a, team_b):
        form = team_form(name, last)
        if not form.ok:
            return form
        forms.append(form)
    if forms[0].facts["team"].id == forms[1].facts["team"].id:
        return failure("not_found", "The same team twice", "Name two different teams to compare.")
    sides, notes = [], [as_of()]
    for form in forms:
        club, record, place = form.facts["team"], form.facts["record"], form.facts["place"]
        sides.append({
            "team": club, "record": record, "league": form.facts["league"], "season": form.facts["season"],
            "position": place["position"] if place else None, "elo": _latest_elo(club.id),
            "matches": form.facts["matches"],
        })
        notes += form.notes[1:]
    if sides[0]["league"] != sides[1]["league"]:
        notes.append("The teams play in different leagues that never meet in this data, so points and Elo ratings are "
                     "not directly comparable.")
    names = [s["team"].name for s in sides]
    keys = (("Matches", "played"), ("Won", "won"), ("Drawn", "drawn"), ("Lost", "lost"), ("Goals for", "goals_for"),
            ("Goals against", "goals_against"), ("Goal difference", "goal_difference"), ("Points", "points"),
            ("Points per game", "points_per_game"), ("Clean sheets", "clean_sheets"))
    rows = [{"measure": label, **{n: s["record"][key] for n, s in zip(names, sides, strict=True)}} for label, key in keys]
    rows.append({"measure": "Results, oldest first",
                 **{n: "".join(s["record"]["letters"]) for n, s in zip(names, sides, strict=True)}})
    rows.append({"measure": "League position",
                 **{n: f"{s['position']} ({s['league']} {s['season']})" for n, s in zip(names, sides, strict=True)}})
    rows.append({"measure": "Elo rating", **{n: s["elo"] for n, s in zip(names, sides, strict=True)}})
    return ToolResult(
        title=f"{names[0]} vs {names[1]}, last {last} league matches",
        detail=f"Record of {names[0]} and {names[1]} over their last {last} league matches, with current Elo ratings.",
        rows=rows, link=f"/teams/{sides[0]['team'].id}", notes=notes, facts={"sides": sides, "last": last},
    )


def team_season(team: str, season: str | None = None) -> ToolResult:
    """Where a team finished in one season, with home and away records and its leading players."""
    found = resolve_team(team)
    if not found.match:
        return unresolved_team(team, found)
    club = found.match
    if season is None:
        latest = _team_matches(club.id, limit=1)
        season = latest[0].season if latest else store.seasons()[-1]
    matches = _team_matches(club.id, season=season)
    if not matches:
        with session_scope() as session:
            known = sorted(set(session.scalars(
                select(Match.season).where(or_(Match.home_team_id == club.id, Match.away_team_id == club.id)))))
        return failure("not_found", f"No {short_season(season)} results for {club.name}",
                       f"No league results of {club.name} are loaded for {short_season(season)}. "
                       f"Available: {join_words([short_season(s) for s in known])}.")
    competition = store.competitions()[matches[0].competition_id]
    place = _place(club.id, season, competition.id)
    finished, caveat = season_state(competition.id, season, place["teams"])
    home = _record(club.id, [m for m in matches if m.home_team_id == club.id])
    away = _record(club.id, [m for m in matches if m.away_team_id == club.id])
    rows = [{"split": label, **{k: r[k] for k in ("played", "won", "drawn", "lost", "goals_for", "goals_against", "points")}}
            for label, r in (("All", place), ("Home", home), ("Away", away))]
    facts: dict[str, Any] = {"team": club, "place": place, "home": home, "away": away, "league": competition.name,
                             "season": short_season(season), "finished": finished}
    with_events = [m for m in matches if m.home_xg is not None]
    notes = [n for n in (caveat,) if n]
    detail = (f"{club.name} in {the_league(competition.name)} {short_season(season)}: position {place['position']} of "
              f"{place['teams']}, {place['points']} points from {place['played']} matches.")
    if with_events:
        scored = sum(m.home_xg if m.home_team_id == club.id else m.away_xg for m in with_events)
        allowed = sum(m.away_xg if m.home_team_id == club.id else m.home_xg for m in with_events)
        facts["xg_for"], facts["xg_against"] = round(scored, 1), round(allowed, 1)
        detail += f" Expected goals: {facts['xg_for']} for, {facts['xg_against']} against."
        frame = store.season_stats()
        squad = frame[(frame["team_id"] == club.id) & (frame["season"] == season)]
        facts["scorers"] = [{"player": r["name"], "goals": int(r["goals"]), "assists": int(r["assists"]), "id": int(i)}
                            for i, r in squad.sort_values(["goals", "assists"], ascending=False).head(3).iterrows()]
        rows += [{"split": f"Leading scorer {n}", "player": s["player"], "goals_for": s["goals"], "assists": s["assists"]}
                 for n, s in enumerate(facts["scorers"], start=1)]
    return ToolResult(title=f"{club.name} {short_season(season)}", detail=detail, rows=rows, link=f"/teams/{club.id}",
                      notes=notes, facts=facts)


def head_to_head(team_a: str, team_b: str, last: int = 10) -> ToolResult:
    """League meetings of two teams."""
    clubs = []
    for name in (team_a, team_b):
        found = resolve_team(name)
        if not found.match:
            return unresolved_team(name, found)
        clubs.append(found.match)
    a, b = clubs
    with session_scope() as session:
        matches = list(session.scalars(select(Match).where(or_(
            and_(Match.home_team_id == a.id, Match.away_team_id == b.id),
            and_(Match.home_team_id == b.id, Match.away_team_id == a.id),
        )).order_by(Match.date.desc())))
    if not matches:
        return failure("not_found", f"{a.name} and {b.name} have not met",
                       f"No league match between {a.name} and {b.name} is in the data. Cups and European matches are "
                       "not included.")
    record = _record(a.id, matches)
    first, latest = matches[-1], matches[0]
    return ToolResult(
        title=f"{a.name} vs {b.name}, league meetings",
        detail=f"{len(matches)} league meetings from {day(first.date)} to {day(latest.date)}: {a.name} won "
               f"{record['won']}, {b.name} won {record['lost']}, {record['drawn']} drawn; goals "
               f"{record['goals_for']}-{record['goals_against']}.",
        rows=[match_row(m) for m in matches[:max(1, min(last, 30))]], link=f"/matches/{latest.id}",
        notes=["League matches only: cups and European matches are not in the data.", as_of()],
        facts={"a": a, "b": b, "record": record, "total": len(matches), "matches": matches},
    )


def data_coverage() -> ToolResult:
    """What is loaded, league by league."""
    rows, by_league = [], {}
    for s in store.league_seasons():
        by_league.setdefault(s.competition, []).append(s)
    for league, items in by_league.items():
        events = [s for s in items if s.event_matches]
        rows.append({
            "league": league, "first_season": short_season(items[0].season), "last_season": short_season(items[-1].season),
            "matches": sum(s.matches for s in items), "last_match": max(s.last_date for s in items).isoformat(),
            "matches_with_events": sum(s.event_matches for s in items),
            "event_seasons": ", ".join(short_season(s.season) for s in events) or "none",
        })
    total, events = sum(r["matches"] for r in rows), sum(r["matches_with_events"] for r in rows)
    players = len(store.season_stats())
    return ToolResult(
        title="Data coverage",
        detail=f"{total:,} league matches, {events:,} of them with event data, and {players:,} player seasons.",
        rows=rows, link="/explainability", notes=[as_of(), players_only_note()],
        facts={"total": total, "events": events, "players": players, "rows": rows},
    )


def players_only_note() -> str:
    from nlp_engine.tools.players import coverage_note

    return coverage_note() + " There are no cup or European matches, transfers, injuries or prices."
