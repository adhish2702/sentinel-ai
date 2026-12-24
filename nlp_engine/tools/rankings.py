"""Rankings of teams, leagues and results. Computed from match results, which cover every loaded season."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import pandas as pd
from sqlalchemy import func, or_, select

from nlp_engine.text import join_words, short_season, the_league
from nlp_engine.tools import store
from nlp_engine.tools.base import ToolResult, failure
from nlp_engine.tools.entities import find_competition, resolve_team
from nlp_engine.tools.teams import as_of, match_row, season_state, unresolved_team
from shared.db import session_scope
from shared.db.models import Match


@dataclass(frozen=True)
class Measure:
    key: str
    label: str  # "goals conceded", used after a number
    pattern: str  # in normalised text
    events: bool = False  # recorded only for matches with event data
    mean: bool = False


# More specific phrases first. "Best defence" asks for the fewest goals conceded, see ``wants_lowest``.
MEASURES = (
    Measure("clean_sheets", "clean sheets", r"clean sheets?|shut ?outs?"),
    Measure("goal_difference", "goal difference", r"goal difference"),
    Measure("xg_against", "expected goals conceded", r"(xg|expected goals) (conceded|against|allowed)|concede\w* .*\b(xg|expected goals)", events=True),
    Measure("xg_for", "expected goals", r"xg|expected goals", events=True),
    Measure("goals_against", "goals conceded", r"conced\w*|goals against|defen[cs]e|defensive record|defensively"),
    Measure("possession", "possession", r"possession", events=True, mean=True),
    Measure("shots", "shots", r"shots?", events=True),
    Measure("corners", "corners", r"corners?", events=True),
    Measure("yellows", "yellow cards", r"yellow cards?|yellows|bookings?", events=True),
    Measure("goals_for", "goals", r"goals?|scored|scoring|attack|attacking record"),
    Measure("points", "points", r"points"),
    Measure("won", "wins", r"wins|victories|won (the )?(most|fewest) (matches|games)|matches won|games won"),
    Measure("lost", "defeats", r"defeats|losses|lost"),
    Measure("drawn", "draws", r"draws|drew|drawn"),
)
BY_KEY = {m.key: m for m in MEASURES}
_LOW = re.compile(r"\b(lowest|fewest|least|worst|weakest|poorest)\b")
_BAD_WHEN_HIGH = ("goals_against", "xg_against", "lost", "yellows")
_QUALITY_WORD = re.compile(r"\b(best|strongest|worst|weakest|poorest|tightest|meanest)\b")


def find_measure(key: str) -> Measure | None:
    return next((m for m in MEASURES if re.search(rf"\b(?:{m.pattern})\b", key)), None)


def wants_lowest(key: str, measure: Measure) -> bool:
    """"Fewest goals conceded" and "best defence" both start with the lowest value; "worst defence" does not."""
    low = bool(_LOW.search(key))
    counted = bool(re.search(r"\b(most|fewest|highest|lowest|least)\b", key))
    judged = bool(_QUALITY_WORD.search(key)) and not counted
    return low != (judged and measure.key in _BAD_WHEN_HIGH)


def _sides(competition_id: int | None, season: str) -> pd.DataFrame:
    """One row per team and match."""
    columns = ("goals", "xg", "shots", "corners", "yellows", "possession")
    query = select(Match.id, Match.competition_id, Match.home_team_id, Match.away_team_id,
                   *(getattr(Match, f"{side}_{c}") for side in ("home", "away") for c in columns)).where(Match.season == season)
    if competition_id:
        query = query.where(Match.competition_id == competition_id)
    with session_scope() as session:
        matches = pd.DataFrame(session.execute(query).mappings().all())
    if matches.empty:
        return matches
    halves = []
    for side, other in (("home", "away"), ("away", "home")):
        half = matches[["competition_id"]].assign(team_id=matches[f"{side}_team_id"])
        for c in columns:
            half[c] = pd.to_numeric(matches[f"{side}_{c}"])
        half["goals_against"], half["xg_against"] = matches[f"{other}_goals"], pd.to_numeric(matches[f"{other}_xg"])
        halves.append(half)
    out = pd.concat(halves, ignore_index=True).rename(columns={"goals": "goals_for", "xg": "xg_for"})
    out["won"], out["lost"] = out["goals_for"] > out["goals_against"], out["goals_for"] < out["goals_against"]
    out["drawn"] = out["goals_for"] == out["goals_against"]
    out["points"] = 3 * out["won"] + out["drawn"]
    out["clean_sheets"] = out["goals_against"] == 0
    out["goal_difference"] = out["goals_for"] - out["goals_against"]
    return out


def last_finished_season() -> str:
    """The running season holds a few rounds only, so an unnamed season means the last complete one."""
    seasons = store.seasons()
    latest = [s for s in store.league_seasons() if s.season == seasons[-1]]
    done = all(season_state(s.competition_id, s.season, 18 if s.matches == 306 else 20)[0] for s in latest)
    return seasons[-1] if done or len(seasons) == 1 else seasons[-2]


def team_ranking(measure: str, competition: str | None = None, season: str | None = None, *, lowest: bool = False,
                 limit: int = 5) -> ToolResult:
    """Teams of one season ordered by one measure."""
    wanted = BY_KEY[measure]
    league = find_competition(competition) if competition else None
    if competition and not league:
        return failure("not_found", f"Unknown competition '{competition}'",
                       f"Leagues in the data: {join_words([c.name for c in store.competitions().values()])}.")
    notes = []
    if wanted.events:
        covered = store.event_seasons()
        if not covered or (season and season not in covered):
            have = join_words([short_season(s) for s in covered]) or "no season"
            return failure("not_found", f"No {wanted.label} for that season", f"Figures on {wanted.label} exist for {have} only.")
        season = season or covered[-1]
        notes.append(f"Figures on {wanted.label} exist only for matches with event data.")
    season = season or last_finished_season()
    sides = _sides(league.id if league else None, season)
    if wanted.events and not sides.empty:
        sides = sides.dropna(subset=[wanted.key])
    where = f"{the_league(league.name)} {short_season(season)}" if league else f"the covered leagues, {short_season(season)}"
    if sides.empty:
        return failure("not_found", f"No {wanted.label} for {where}", f"There are no figures on {wanted.label} for {where}.")
    grouped = sides.groupby("team_id")
    frame = pd.DataFrame({"played": grouped.size(), "value": grouped[wanted.key].mean() if wanted.mean else grouped[wanted.key].sum(),
                          "competition_id": grouped["competition_id"].first()})
    names, leagues = store.teams(), store.competitions()
    frame["team"] = [names[i].name for i in frame.index]
    frame = frame.sort_values(["value", "team"], ascending=[lowest, True])
    exact = 1 if wanted.mean or wanted.key.startswith("xg") else 0
    rows = []
    for position, (team_id, r) in enumerate(frame.head(max(1, min(limit, 20))).iterrows(), start=1):
        value = round(float(r["value"]), exact) if exact else int(r["value"])
        rows.append({"position": position, "team": r["team"], "league": leagues[r["competition_id"]].name, "played": int(r["played"]),
                     wanted.key: value, **({} if wanted.mean else {"per_match": round(float(r["value"]) / r["played"], 2)}),
                     "team_id": int(team_id)})
    if not league and frame["played"].nunique() > 1:
        notes.append("The leagues have different numbers of matches, so compare the figures per match as well.")
    if season == store.seasons()[-1]:
        notes.append(as_of())
    order = "lowest" if lowest else "highest"
    return ToolResult(
        title=f"Teams by {wanted.label}, {short_season(season)}",
        detail=f"Teams of {where} ordered by {wanted.label}, {order} first, computed from match results.",
        rows=rows, link=f"/teams/{rows[0]['team_id']}", notes=notes,
        facts={"measure": wanted, "rows": rows, "where": where, "lowest": lowest,
               "level": int((frame["value"].round(exact) == rows[0][wanted.key]).sum())},
    )


def league_ranking(season: str | None = None) -> ToolResult:
    """The leagues side by side, highest scoring first. All loaded seasons unless one is named."""
    query = select(Match.competition_id, func.count().label("matches"),
                   func.sum(Match.home_goals + Match.away_goals).label("goals"),
                   func.count().filter(Match.home_goals > Match.away_goals).label("home"),
                   func.count().filter(Match.home_goals == Match.away_goals).label("draw")).group_by(Match.competition_id)
    if season:
        query = query.where(Match.season == season)
    with session_scope() as session:
        found = session.execute(query).all()
    loaded = store.seasons()
    if not found:
        return failure("not_found", "No results for that season",
                       f"Results run from {short_season(loaded[0])} to {short_season(loaded[-1])}.")
    rows = []
    for r in found:
        home, draw = 100 * r.home / r.matches, 100 * r.draw / r.matches
        rows.append({"league": store.competitions()[r.competition_id].name, "matches": r.matches,
                     "goals_per_match": round(r.goals / r.matches, 2), "home_win_pct": round(home, 1), "draw_pct": round(draw, 1),
                     "away_win_pct": round(100 - home - draw, 1)})
    rows.sort(key=lambda r: (-r["goals_per_match"], r["league"]))
    period = short_season(season) if season else f"{short_season(loaded[0])} to {short_season(loaded[-1])}"
    return ToolResult(title=f"Leagues compared, {period}", detail=f"Goals and results per match in each league, {period}.", rows=rows,
                      link="/dashboard", notes=[] if season and season != loaded[-1] else [as_of()],
                      facts={"rows": rows, "period": period})


def biggest_wins(competition: str | None = None, season: str | None = None, team: str | None = None, *, by: str = "margin",
                 outcome: str = "any", limit: int = 5) -> ToolResult:
    """Matches ordered by winning margin, or by the total number of goals. ``outcome`` is seen from ``team``."""
    league = find_competition(competition) if competition else None
    club = None
    if team:
        found = resolve_team(team)
        if not found.match:
            return unresolved_team(team, found)
        club = found.match
    margin, total = func.abs(Match.home_goals - Match.away_goals), Match.home_goals + Match.away_goals
    query = select(Match)
    if league:
        query = query.where(Match.competition_id == league.id)
    if season:
        query = query.where(Match.season == season)
    if club:
        won = or_((Match.home_team_id == club.id) & (Match.home_goals > Match.away_goals),
                  (Match.away_team_id == club.id) & (Match.away_goals > Match.home_goals))
        lost = or_((Match.home_team_id == club.id) & (Match.home_goals < Match.away_goals),
                   (Match.away_team_id == club.id) & (Match.away_goals < Match.home_goals))
        query = query.where({"won": won, "lost": lost}.get(outcome, or_(Match.home_team_id == club.id, Match.away_team_id == club.id)))
    order = (total.desc(), margin.desc()) if by == "goals" else (margin.desc(), total.desc())
    with session_scope() as session:
        matches = list(session.scalars(query.order_by(*order, Match.date.desc()).limit(max(1, min(limit, 20)))))
    loaded = store.seasons()
    period = short_season(season) if season else f"{short_season(loaded[0])} to {short_season(loaded[-1])}"
    where = f"{the_league(league.name) if league else 'the covered leagues'}, {period}"
    if not matches:
        return failure("not_found", "No such match", f"No match fits that description in {where}.")
    kind = "Highest scoring matches" if by == "goals" else "Heaviest defeats" if outcome == "lost" else "Biggest wins"
    return ToolResult(
        title=f"{kind}{f' of {club.name}' if club else ''}, {period}",
        detail=f"League matches in {where}, ordered by {'total goals' if by == 'goals' else 'winning margin, then goals'}.",
        rows=[match_row(m) for m in matches], link=f"/matches/{matches[0].id}",
        notes=["League matches only: cups and European matches are not in the data."],
        facts={"kind": kind, "club": club, "where": where, "matches": matches, "by": by})


def measure_values(result: ToolResult) -> list[tuple[dict[str, Any], Any]]:
    """Rows with the value they are ranked by."""
    return [(r, r[result.facts["measure"].key]) for r in result.facts["rows"]]


__all__ = ["BY_KEY", "MEASURES", "Measure", "biggest_wins", "find_measure", "last_finished_season", "league_ranking", "measure_values",
           "team_ranking", "wants_lowest"]
