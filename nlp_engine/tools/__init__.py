"""Typed, read-only queries over the football database.

These functions are the only source of figures in an answer. ``TOOLS`` lists them for language models;
``run_tool`` validates the arguments, which are untrusted, before anything reaches the database.
Nothing here accepts SQL.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from ml_engine.metrics_catalogue import METRIC_KEYS
from nlp_engine.tools import matches, players, predictions, rankings, store, teams
from nlp_engine.tools.base import Tool, ToolResult, failure
from nlp_engine.tools.entities import (
    describe_player,
    find_dates,
    find_season,
    search_players,
)
from nlp_engine.tools.entities import resolve_team as _resolve_team

log = logging.getLogger("sentinel.nlp.tools")

Name = Field(min_length=1, max_length=80)
Season = Field(default=None, max_length=20, description='Season such as "2015/16". Omit for the latest.')
League = Literal["Premier League", "La Liga", "Serie A", "Bundesliga", "Ligue 1"]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FindPlayer(Arguments):
    name: str = Name


class FindTeam(Arguments):
    name: str = Name


class FindMatch(Arguments):
    team_a: str = Name
    team_b: str = Name
    season: str | None = Season
    date: str | None = Field(default=None, max_length=30, description="YYYY-MM-DD, a month such as 2015-11, or a year")
    goals_a: int | None = Field(default=None, ge=0, le=20, description="Goals of team_a, if the score is known")
    goals_b: int | None = Field(default=None, ge=0, le=20)


class PlayerSeason(Arguments):
    player: str = Name
    team: str | None = Field(default=None, max_length=80, description="Club, to tell players with the same name apart")


class ComparePlayers(Arguments):
    players: list[str] = Field(min_length=2, max_length=4)


class TopPlayers(Arguments):
    metric: str = Field(max_length=40, description="One of: " + ", ".join([*players.TOTALS, *METRIC_KEYS]))
    competition: League | None = None
    position_group: Literal["GK", "DF", "MF", "FW"] | None = None
    team: str | None = Field(default=None, max_length=80)
    limit: int = Field(default=10, ge=1, le=25)


class TeamForm(Arguments):
    team: str = Name
    last: int = Field(default=10, ge=1, le=38, description="Number of latest league matches")


class CompareTeams(Arguments):
    team_a: str = Name
    team_b: str = Name
    last: int = Field(default=10, ge=1, le=38)


class TeamSeason(Arguments):
    team: str = Name
    season: str | None = Season


class Standings(Arguments):
    competition: League
    season: str | None = Season


class TeamRanking(Arguments):
    measure: Literal["goals_for", "goals_against", "goal_difference", "points", "won", "drawn", "lost", "clean_sheets", "xg_for",
                     "xg_against", "shots", "corners", "yellows", "possession"]
    competition: League | None = None
    season: str | None = Season
    lowest: bool = Field(default=False, description="True to list the lowest values first, e.g. fewest goals conceded")
    limit: int = Field(default=5, ge=1, le=20)


class LeagueRanking(Arguments):
    season: str | None = Field(default=None, max_length=20, description='Season such as "2015/16". Omit for all seasons together.')


class BiggestWins(Arguments):
    competition: League | None = None
    season: str | None = Field(default=None, max_length=20, description='Season such as "2015/16". Omit for all seasons.')
    team: str | None = Field(default=None, max_length=80)
    by: Literal["margin", "goals"] = Field(default="margin", description="goals: highest scoring matches")
    outcome: Literal["any", "won", "lost"] = Field(default="any", description="Result seen from team")
    limit: int = Field(default=5, ge=1, le=20)


class HeadToHead(Arguments):
    team_a: str = Name
    team_b: str = Name
    last: int = Field(default=10, ge=1, le=30)


class MatchFacts(Arguments):
    match_id: int = Field(ge=1, description="match_id from find_match")
    best: int = Field(default=5, ge=1, le=30, description="How many best performers to list")


class PredictFixture(Arguments):
    home_team: str = Name
    away_team: str = Name


class SimilarPlayers(Arguments):
    player: str = Name
    limit: int = Field(default=5, ge=1, le=15)
    competition: League | None = None


class ModelQuality(Arguments):
    model: Literal["match_outcome", "xg", "player_clusters", "player_anomaly", "match_anomaly", "form_sequence",
                   "role_cnn", "player_autoencoder"] | None = None


class NoArguments(Arguments):
    pass


class SearchDocuments(Arguments):
    query: str = Field(min_length=2, max_length=300)
    limit: int = Field(default=4, ge=1, le=8)


def _find_player(name: str) -> ToolResult:
    hits = [ref for _, ref in search_players(name)]
    if not hits:
        return failure("not_found", f"No player called '{name}'",
                       f"There is no player called '{name}' in the event data. {players.coverage_note()}")
    return ToolResult(
        title=f"Players matching '{name}'", detail="Name search over players with event data.",
        rows=[{"player_id": r.id, "player": r.name, "full_name": r.full_name, "team": r.team, "league": r.competition}
              for r in hits], link=f"/players/{hits[0].id}", facts={"names": [describe_player(r) for r in hits]},
    )


def _find_team(name: str) -> ToolResult:
    found = _resolve_team(name)
    if not found.candidates:
        return teams.unresolved_team(name, found)
    return ToolResult(title=f"Teams matching '{name}'", detail="Name search over clubs.",
                      rows=[{"team_id": t.id, "team": t.name, "country": t.country} for t in found.candidates],
                      link=f"/teams/{found.candidates[0].id}")


def _find_match(team_a: str, team_b: str, season: str | None = None, date: str | None = None,
                goals_a: int | None = None, goals_b: int | None = None) -> ToolResult:
    parsed = None
    if date:
        parts = date.split("-")
        parsed = find_dates(date if len(parts) != 2 else f"{_month(parts[1])} {parts[0]}")
        if parsed is None:
            return failure("not_found", f"Unreadable date '{date}'", "Use YYYY-MM-DD, YYYY-MM or YYYY.")
    score = (goals_a, goals_b) if goals_a is not None and goals_b is not None else None
    return matches.find_match(team_a, team_b, _season(season), parsed, score, prefer_events=not (season or date))


def _month(number: str) -> str:
    names = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
             "november", "december")
    return names[int(number) - 1] if number.isdigit() and 1 <= int(number) <= 12 else "unknown"


def _season(value: str | None) -> str | None:
    """Accepts "2015/16", "2015/2016", "2015" and phrases such as "last season"."""
    if not value:
        return None
    return find_season(value) or find_season(f"season {value}") or value


def _search_documents(query: str, limit: int = 4) -> list[ToolResult]:
    from nlp_engine.retrieval.index import IndexNotBuilt, search

    try:
        hits = search(query, k=limit)
    except IndexNotBuilt as exc:
        return [failure("unavailable", "Document search is not available", str(exc))]
    if not hits:
        return [failure("not_found", "No matching document", f"No indexed document matches '{query}'.")]
    return [document_result(h) for h in hits]


def document_result(hit: dict[str, Any]) -> ToolResult:
    return ToolResult(title=hit["title"], detail=hit["text"], link=hit["link"], kind="document", score=hit["score"],
                      facts={"doc_id": hit["id"], "doc_kind": hit["kind"]})


TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("find_player", "Look up players by name. Accents and small typos do not matter. Use it when a name is "
         "ambiguous.", FindPlayer, _find_player),
    Tool("find_team", "Look up clubs by name or nickname.", FindTeam, _find_team),
    Tool("find_match", "Find league matches between two teams, optionally by season, date or score. Returns match_id "
         "values for match_facts and says whether event data exists.", FindMatch, _find_match),
    Tool("player_season", "Season statistics, per-90 metrics, percentiles, strengths and weaknesses of one player. "
         "Player data exists for 2015/16 only.", PlayerSeason, players.player_season),
    Tool("compare_players", "Statistics of two to four players side by side (2015/16 only).", ComparePlayers,
         players.compare_players),
    Tool("top_players", "Ranking of players by a season total or per-90 metric (2015/16 only).", TopPlayers,
         players.top_players),
    Tool("similar_players", "Players with the most similar playing profile (2015/16 only).", SimilarPlayers,
         players.similar_players),
    Tool("team_form", "Latest league matches and points per game of one team.", TeamForm, teams.team_form),
    Tool("compare_teams", "Recent league form and Elo rating of two teams side by side.", CompareTeams,
         teams.compare_teams),
    Tool("team_season", "Final or current position, record and home/away split of a team in one season.", TeamSeason,
         lambda team, season=None: teams.team_season(team, _season(season))),
    Tool("standings", "League table of one season.", Standings,
         lambda competition, season=None: teams.standings(competition, _season(season))),
    Tool("team_ranking", "Teams of one season ordered by goals, goals conceded, wins, clean sheets, xG and more.", TeamRanking,
         lambda measure, competition=None, season=None, lowest=False, limit=5:
         rankings.team_ranking(measure, competition, _season(season), lowest=lowest, limit=limit)),
    Tool("league_ranking", "Goals per match and home, draw and away shares of every league.", LeagueRanking,
         lambda season=None: rankings.league_ranking(_season(season))),
    Tool("biggest_wins", "Matches with the largest winning margin or the most goals.", BiggestWins,
         lambda competition=None, season=None, team=None, by="margin", outcome="any", limit=5:
         rankings.biggest_wins(competition, _season(season), team, by=by, outcome=outcome, limit=limit)),
    Tool("head_to_head", "League meetings of two teams with the overall record.", HeadToHead, teams.head_to_head),
    Tool("match_facts", "Result, statistics, goals and the best performers of one match.", MatchFacts,
         matches.match_facts),
    Tool("predict_fixture", "Win, draw and loss probabilities for a fixture, with the factors behind them. "
         "home_team plays at home.", PredictFixture, predictions.predict_fixture),
    Tool("model_quality", "Measured test accuracy and calibration of the trained models.", ModelQuality,
         predictions.model_quality),
    Tool("data_coverage", "Which leagues, seasons and matches are loaded.", NoArguments, teams.data_coverage),
    Tool("search_documents", "Search methodology, glossary, player profiles, team seasons and match reports. Use it "
         "for definitions (what is xG), how scores are computed and model limits.", SearchDocuments, _search_documents),
)}


def run_tool(name: str, arguments: dict[str, Any]) -> list[ToolResult]:
    """Validate and run one tool call made by a language model. Failures come back as results, not exceptions."""
    tool = TOOLS.get(name)
    if tool is None:
        return [failure("not_found", f"Unknown tool '{name[:40]}'", f"Available tools: {', '.join(TOOLS)}.")]
    try:
        parsed = tool.arguments.model_validate(arguments)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in exc.errors()[:4])
        return [failure("not_found", f"Invalid arguments for {name}", problems)]
    try:
        result = tool.run(**parsed.model_dump())
    except SQLAlchemyError:
        log.exception("Tool %s failed", name)
        return [failure("unavailable", f"{name} failed", "The database could not be queried.")]
    return result if isinstance(result, list) else [result]


__all__ = ["TOOLS", "Tool", "ToolResult", "document_result", "run_tool", "store"]
