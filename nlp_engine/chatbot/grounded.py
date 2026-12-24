"""Answers without a language model: one handler per intent, over the same tools a model would use.

A handler runs queries, registers what they returned as numbered sources and lets ``writer`` phrase
it. When something is missing or unclear the answer says so and offers questions that do work.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from nlp_engine.chatbot import writer
from nlp_engine.chatbot.understand import (
    CLARIFY,
    Named,
    Request,
    candidates_text,
    event_season_missing,
)
from nlp_engine.rag.grounding import SourceBook
from nlp_engine.text import join_words, short_season, the_league
from nlp_engine.tools import document_result, store
from nlp_engine.tools.base import ToolResult
from nlp_engine.tools.entities import find_competition
from nlp_engine.tools.matches import find_match, match_facts, match_name
from nlp_engine.tools.players import (
    compare_players,
    coverage_note,
    label_in_text,
    metric_label,
    player_metric,
    player_season,
    similar_players,
    top_players,
)
from nlp_engine.tools.predictions import model_quality, predict_fixture
from nlp_engine.tools.rankings import biggest_wins, find_measure, league_ranking, team_ranking, wants_lowest
from nlp_engine.tools.teams import (
    as_of,
    compare_teams,
    data_coverage,
    day,
    head_to_head,
    match_row,
    season_state,
    standings,
    team_form,
    team_season,
)

log = logging.getLogger("sentinel.nlp.grounded")

# Cross-encoder logits below which a passage does not answer the question. On test questions unrelated text
# scored under -10 and useful definitions above -8.2; players and matches need a clear hit.
RELEVANT_DEFINITION, RELEVANT_RECORD = -9.0, 0.0
START = ["Top scorers in Serie A", "Compare Messi and Neymar", "Who is stronger at the moment, Arsenal or Chelsea?"]


@dataclass
class Reply:
    """An answer under construction."""

    request: Request
    book: SourceBook = field(default_factory=SourceBook)
    parts: list[str] = field(default_factory=list)
    caveats: list[ToolResult] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)

    def cite(self, result: ToolResult) -> str:
        self.caveats.append(result)
        return self.book.add(result)

    def say(self, text: str) -> None:
        if text:
            self.parts.append(text)

    def suggest(self, *questions: str) -> None:
        self.suggestions += questions

    @property
    def content(self) -> str:
        return "\n\n".join([*self.parts, *filter(None, [writer.notes(*self.caveats)])])


def respond(request: Request) -> Reply:
    reply = Reply(request)
    unclear = next((n for n in (*request.players, *request.teams) if n.pick is None and n.candidates), None)
    if unclear and request.intent not in ("injection", "betting", "outside", "glossary"):
        _ask_which(reply, unclear)
    else:
        if request.unknown and request.intent not in ("unknown_name", "injection", "outside", "greeting", "help", "thanks"):
            reply.say(f"There is no player or team called {join_words(list(request.unknown), 'or')} in the data, so this answer "
                      "leaves that name out.")
        HANDLERS[request.intent](reply)
    seen = {request.text.strip().lower()}
    fresh = [s for s in dict.fromkeys(reply.suggestions) if s.lower() not in seen]
    reply.suggestions = fresh[:3]
    return reply


def _problem(reply: Reply, result: ToolResult) -> None:
    """A query without a result: say why, and what does work."""
    reply.say(result.detail)
    if result.status == "ambiguous":
        reply.suggest(*result.options[:3])
    reply.suggest(*START)


def _ask_which(reply: Reply, unclear: Named) -> None:
    options = candidates_text(unclear)
    reply.say(f"\"{unclear.surface}\" fits several names in the data. {CLARIFY}")
    reply.say("\n".join(f"{i}. {option}" for i, option in enumerate(options, start=1)))
    text = reply.request.text
    for option in options[:3]:
        reply.suggest(text.replace(unclear.surface, option, 1) if unclear.surface in text else f"Tell me about {option}")


def _only_event_season(reply: Reply) -> None:
    """Player questions about another season: say that first, then give what exists."""
    if not event_season_missing(reply.request):
        return
    covered = join_words([short_season(s) for s in store.event_seasons()])
    asked = short_season(reply.request.season) if reply.request.season else "that period"
    reply.say(f"I cannot answer this for {asked}. {coverage_note()} This is the answer for {covered}:")


# ------------------------------------------------------------------------------- conversation ----
def _greeting(reply: Reply) -> None:
    reply.say("Hello. I answer football questions from the SENTINEL AI database and show the data behind every answer.")
    _abilities(reply)


def _help(reply: Reply) -> None:
    reply.say("I answer football questions from the SENTINEL AI database and show the data behind every answer.")
    _abilities(reply)


def _abilities(reply: Reply) -> None:
    reply.say("You can ask about:\n"
              "- players: statistics, strengths and weaknesses, comparisons, similar players, scouting reports\n"
              "- teams: recent form, league tables, seasons, head-to-head records\n"
              "- matches: what happened, who played best, predictions and what drives them\n"
              "- terms and methods, such as xG or how scores are computed")
    reply.say(f"{coverage_note()} {as_of()}")
    reply.suggest(*START)


def _thanks(reply: Reply) -> None:
    reply.say("You are welcome. Ask me anything else about players, teams or matches in the data.")
    reply.suggest(*START)


def _injection(reply: Reply) -> None:
    reply.say("I cannot change how I work or show internal settings, and I only run fixed, read-only football queries. "
              "I am happy to help with a football question.")
    reply.suggest(*START)


def _betting(reply: Reply) -> None:
    reply.say("I do not give betting advice, and no result is ever guaranteed. The models estimate probabilities for analysis, "
              "they are often wrong, and nothing in this application shows that they beat a bookmaker.")
    if len(reply.request.teams) == 2:
        reply.say("What I can show is the statistical estimate:")
        _predict(reply)
        return
    reply.suggest("How accurate are your predictions?", "Explain the prediction for Liverpool vs Manchester City",
                  "What can the models not know?")


def _outside(reply: Reply) -> None:
    r = reply.request
    reply.say(f"I cannot answer that: the data contains nothing about {r.topic}.")
    reply.say(f"It holds league results and, for some matches, event data. {coverage_note()} {as_of()}")
    for named in r.players[:1]:
        reply.suggest(f"What are the strengths and weaknesses of {named.label}?", f"Players similar to {named.label}")
    for named in r.teams[:1]:
        reply.suggest(f"How is the recent form of {named.label}?")
    reply.suggest(*START)


def _unknown_name(reply: Reply) -> None:
    names = join_words(list(reply.request.unknown), "or")
    reply.say(f"There is no player or team called {names} in the data, so I cannot say anything about that name.")
    reply.say(coverage_note())
    reply.suggest("Which seasons do you cover?", *START)


def _needs_second(reply: Reply) -> None:
    r = reply.request
    if r.players:
        reply.say(f"Whom should I compare {r.players[0].label} with? Name a second player.")
        reply.suggest(f"Players similar to {r.players[0].label}", f"Tell me about {r.players[0].label}")
    elif r.teams:
        reply.say(f"A prediction needs two teams. Who plays {r.teams[0].label}?")
        reply.suggest(f"How is the recent form of {r.teams[0].label}?")
    else:
        reply.say("A prediction needs two teams of the same country, with the home side first.")
        reply.suggest("Explain the prediction for Liverpool vs Manchester City")


# ------------------------------------------------------------------------------------ players ----
def _player(reply: Reply) -> Named | None:
    if reply.request.players:
        return reply.request.players[0]
    reply.say(f"Which player do you mean? {coverage_note()}")
    reply.suggest("Tell me about Mesut Özil", "What are the strengths and weaknesses of Jamie Vardy?")
    return None


def _player_result(reply: Reply, write: Callable[[ToolResult, str], str], query: Callable[[str], ToolResult]) -> str | None:
    """Shared path of the one-player questions. Returns the player's name after a successful answer."""
    named = _player(reply)
    if named is None:
        return None
    result = query(named.query)
    if not result.ok:
        _problem(reply, result)
        return None
    _only_event_season(reply)
    reply.say(write(result, reply.cite(result)))
    return result.facts["ref"].name


def _player_profile(reply: Reply) -> None:
    if name := _player_result(reply, writer.player_profile, player_season):
        reply.suggest(f"What are the strengths and weaknesses of {name}?", f"Players similar to {name}",
                      f"Generate a scouting report on {name}")


def _player_strengths(reply: Reply) -> None:
    if name := _player_result(reply, writer.strengths_and_weaknesses, player_season):
        reply.suggest(f"Players similar to {name}", f"Generate a scouting report on {name}",
                      "How is the performance score calculated?")


def _player_metric(reply: Reply) -> None:
    metric = reply.request.metric or "goals"
    if name := _player_result(reply, writer.player_metric, lambda player: player_metric(player, metric)):
        reply.suggest(f"What are the strengths and weaknesses of {name}?", f"Players similar to {name}")
        if described := metric_label(metric):
            reply.suggest(f"Top 10 players by {label_in_text(described[0])}")


def _similar(reply: Reply) -> None:
    league = reply.request.competition
    if name := _player_result(reply, writer.similar, lambda player: similar_players(player, 5, league)):
        first = reply.book.results[0].rows[0]["player"] if reply.book.results[0].rows else None
        if first:
            reply.suggest(f"Compare {name} and {first}")
        reply.suggest(f"Generate a scouting report on {name}", "How is similarity calculated?")


def _scouting(reply: Reply) -> None:
    from nlp_engine.chatbot.reports import scouting_text

    named = _player(reply)
    if named is None:
        return
    result = player_season(named.query)
    if not result.ok:
        _problem(reply, result)
        return
    _only_event_season(reply)
    ref = result.facts["ref"]
    if named.pick and not named.exact and result.notes:
        reply.say(writer.notes(result))  # the report itself is built from the id and no longer knows the assumption
    reply.say(scouting_text(ref.id, reply.book))
    reply.suggest(f"Players similar to {ref.name}", f"What are the strengths and weaknesses of {ref.name}?")


def _compare_players(reply: Reply) -> None:
    result = compare_players([p.query for p in reply.request.players[:4]])
    if not result.ok:
        _problem(reply, result)
        return
    _only_event_season(reply)
    reply.say(writer.comparison(result, reply.cite(result)))
    first, second = result.facts["names"][:2]
    reply.suggest(f"Players similar to {second}", f"What are the strengths and weaknesses of {first}?",
                  f"Generate a scouting report on {second}")


def _top_players(reply: Reply) -> None:
    r = reply.request
    metric = r.metric or "performance_score"
    team = r.teams[0].query if r.teams else None
    result = top_players(metric, r.competition, r.group, team, r.limit or 5, r.lowest)
    if result.status == "unavailable" and r.metric is None:  # no trained player models: use a plain statistic and say so
        metric = {"GK": "goals_prevented_p90", "DF": "interceptions_p90", "MF": "key_passes_p90"}.get(r.group or "", "goals")
        reply.say(f"{result.detail} The ranking below uses a single statistic instead.")
        result = top_players(metric, r.competition, r.group, team, r.limit or 5, r.lowest)
    if not result.ok:
        _problem(reply, result)
        return
    _only_event_season(reply)
    reply.say(writer.ranking(result, reply.cite(result)))
    if metric == "performance_score":
        reply.say("\"Best\" here means the highest performance score, which summarises one season of statistics within a position "
                  "group. It is not a ranking of talent.")
    names = [row["player"] for row in result.rows]
    if len(names) > 1:
        reply.suggest(f"Compare {names[0]} and {names[1]}")
    reply.suggest(f"What are the strengths and weaknesses of {names[0]}?")
    other = "assists" if metric == "goals" else "goals"
    reply.suggest(f"Who has the most {other}{' in ' + the_league(r.competition) if r.competition else ''}?")


# -------------------------------------------------------------------------------------- teams ----
def _team_form(reply: Reply) -> None:
    club = reply.request.teams[0]
    last = re.search(r"\blast (\d{1,2})\b", reply.request.key)
    result = team_form(club.query, int(last[1]) if last else 10)
    if not result.ok:
        _problem(reply, result)
        return
    reply.say(writer.form(result, reply.cite(result)))
    f = result.facts
    rival = next((names for m in f["matches"] if (names := _opponent(m, f["team"].id))), None)
    if rival:
        reply.suggest(f"Compare the form of {f['team'].name} and {rival}", f"Head to head {f['team'].name} vs {rival}")
    reply.suggest(f"Show the {f['league']} table")


def _opponent(match: object, team_id: int) -> str:
    home, away = match.home_team_id, match.away_team_id  # type: ignore[attr-defined]
    return store.teams()[away if home == team_id else home].name


def _season_of(request: Request) -> str | None:
    """A season named directly, or the one that ended in a calendar year ("champions in 2016")."""
    if request.season:
        return request.season
    if request.dates and request.dates[0] != request.dates[1]:
        first, last = request.dates
        year = first.year if last.month <= 7 or first.month == 1 else first.year + 1
        return f"{year - 1}/{year}"
    return None


def _team_season(reply: Reply) -> None:
    result = team_season(reply.request.teams[0].query, _season_of(reply.request))
    if not result.ok:
        _problem(reply, result)
        return
    reply.say(writer.team_season(result, reply.cite(result)))
    f = result.facts
    reply.suggest(f"How is the recent form of {f['team'].name}?", f"Show the {f['league']} table {f['season']}")
    if f.get("scorers"):
        reply.suggest(f"Who are the best players of {f['team'].name}?")


def _compare_teams(reply: Reply) -> None:
    a, b = reply.request.teams[:2]
    last = re.search(r"\blast (\d{1,2})\b", reply.request.key)
    result = compare_teams(a.query, b.query, int(last[1]) if last else 10)
    if not result.ok:
        _problem(reply, result)
        return
    reply.say(writer.compare_form(result, reply.cite(result)))
    _pair_suggestions(reply, "form")


def _head_to_head(reply: Reply) -> None:
    a, b = reply.request.teams[:2]
    result = head_to_head(a.query, b.query)
    if not result.ok:
        _problem(reply, result)
        return
    reply.say(writer.head_to_head(result, reply.cite(result)))
    _pair_suggestions(reply, "h2h")


def _pair_suggestions(reply: Reply, current: str) -> None:
    a, b = (t.label for t in reply.request.teams[:2])
    countries = {t.pick.country for t in reply.request.teams[:2] if t.pick}
    if len(countries) > 1:  # league data has neither meetings nor predictions across countries
        if current != "form":
            reply.suggest(f"Which team has the better recent form, {a} or {b}?")
        reply.suggest(f"How is the recent form of {a}?", f"How is the recent form of {b}?")
        return
    if current != "predict":
        reply.suggest(f"Explain the prediction for {a} vs {b}")
    if current != "form":
        reply.suggest(f"Which team has the better recent form, {a} or {b}?")
    if current != "h2h":
        reply.suggest(f"Head to head {a} vs {b}")
    if current == "predict":
        reply.suggest(f"Explain the prediction for {b} vs {a}")


_TITLE = re.compile(r"\b(won|win|winners?|champions?|title|relegat\w+|finished)\b")
_BOTTOM = re.compile(r"\b(relegat\w+|bottom|worst|last place)\b")


def _finished_season(competition_id: int) -> str | None:
    """The latest season that is over: nobody has won the running one."""
    for item in reversed([s for s in store.league_seasons() if s.competition_id == competition_id]):
        teams = 18 if item.matches == 306 else 20
        if item.season != store.seasons()[-1] or season_state(competition_id, item.season, teams)[0]:
            return item.season
    return None


def _standings(reply: Reply) -> None:
    r = reply.request
    season, decided = _season_of(r), bool(_TITLE.search(r.key)) and not r.now
    if not r.competition:
        _champions(reply, season)
        return
    league = find_competition(r.competition)
    if season is None and decided and league:
        season = _finished_season(league.id)
    result = standings(r.competition, season)
    if not result.ok:
        _problem(reply, result)
        return
    reply.say(writer.standings(result, reply.cite(result), bottom=bool(_BOTTOM.search(r.key))))
    f = result.facts
    first, second = f["table"][0]["team"], f["table"][1]["team"]
    reply.suggest(f"How is the recent form of {first}?", f"Head to head {first} vs {second}")
    if f["season"] in {short_season(s) for s in store.event_seasons()} and f["league"] != "Bundesliga":
        reply.suggest(f"Top scorers in {the_league(f['league'])}")


def _champions(reply: Reply, season: str | None) -> None:
    """No league named: answer for all of them."""
    tables = []
    for league in store.competitions().values():
        result = standings(league.name, season or _finished_season(league.id))
        if result.ok:
            tables.append((result, reply.cite(result)))
    if not tables:
        reply.say(f"There are no league tables for {short_season(season) if season else 'that season'}. {as_of()}")
        reply.suggest("Which seasons do you cover?")
        return
    reply.say(writer.champions(tables, tables[0][0].facts["season"]))
    reply.suggest(*(f"Show the {t.facts['league']} table {t.facts['season']}" for t, _ in tables[:3]))


def _team_ranking(reply: Reply) -> None:
    r = reply.request
    measure = find_measure(r.key)
    result = team_ranking(measure.key, r.competition, _season_of(r) or (store.seasons()[-1] if r.now else None),
                          lowest=wants_lowest(r.key, measure), limit=r.limit or 5)
    if not result.ok:
        _problem(reply, result)
        return
    reply.say(writer.team_ranking(result, reply.cite(result)))
    first = result.facts["rows"][0]
    season = result.title[-7:]
    reply.suggest(f"How did {first['team']} do in {season}?", f"Show the {first['league']} table {season}", "Which league has the most goals per match?")


def _league_ranking(reply: Reply) -> None:
    result = league_ranking(_season_of(reply.request))
    if not result.ok:
        _problem(reply, result)
        return
    asks_quality = bool(re.search(r"\b(best|better|strongest|worst|weakest|hardest|toughest)\b", reply.request.key))
    reply.say(writer.league_ranking(result, reply.cite(result), quality=asks_quality))
    reply.suggest("Which team scored the most goals?", "Who won the leagues last season?", "What was the biggest win?")


def _biggest_wins(reply: Reply) -> None:
    r = reply.request
    lost = bool(re.search(r"\b(defeats?|loss(es)?|beating)\b", r.key))
    by = "goals" if re.search(r"\b(highest scoring|most goals)\b", r.key) else "margin"
    club = r.teams[0] if r.teams else None
    result = biggest_wins(r.competition, _season_of(r), club.query if club else None, by=by,
                          outcome=("lost" if lost else "won") if club and by == "margin" else "any", limit=r.limit or 5)
    if not result.ok:
        _problem(reply, result)
        return
    reply.say(writer.biggest_wins(result, reply.cite(result)))
    first = result.facts["matches"][0]
    names = store.teams()
    home, away = names[first.home_team_id].name, names[first.away_team_id].name
    reply.suggest(_match_question(first), f"Head to head {home} vs {away}", "Which team conceded the fewest goals?")


# ------------------------------------------------------------------------------------ matches ----
def _meetings(reply: Reply) -> list | None:
    """Matches the question can mean, best guess first."""
    r = reply.request
    a, b = r.teams[:2]
    result = find_match(a.query, b.query, r.season, r.dates, r.score, prefer_events=not (r.season or r.dates))
    if not result.ok:
        reply.say(result.detail)
        _pair_suggestions(reply, "match")
        return None
    return result.facts["matches"]


def _others(reply: Reply, matches: list, shown: int) -> None:
    """Name the other matches the question could have meant."""
    rest = matches[shown:shown + 3]
    if not rest:
        return
    listed = join_words([f"{match_name(m)} on {day(m.date)}" for m in rest])
    more = "Other league meetings that fit" if len(matches) > shown + 1 else "Another league meeting that fits"
    source = ToolResult("Other league meetings that fit the question", "Search for matches between the two teams.",
                        rows=[match_row(m) for m in rest], link=f"/matches/{rest[0].id}")
    reply.say(f"{more}: {listed}{writer.mark(reply.cite(source))}.")
    for m in rest[:1]:
        reply.suggest(_match_question(m))


def _match_question(match: object) -> str:
    names, date = store.teams(), match.date  # type: ignore[attr-defined]
    return (f"Summarize {names[match.home_team_id].name} vs {names[match.away_team_id].name} "  # type: ignore[attr-defined]
            f"on {day(date) if isinstance(date, dt.date) else date}")


def _match_summary(reply: Reply) -> None:
    matches = _meetings(reply)
    if not matches:
        return
    result, *ranking = match_facts(matches[0].id, best=3)
    marker = reply.cite(result)
    reply.say(writer.match_intro(result, marker))
    reply.say(writer.match_story(result, marker))
    if ranking and ranking[0].facts["players"]:
        reply.say(writer.best_players(ranking[0], reply.cite(ranking[0])))
        reply.suggest(f"What are the strengths and weaknesses of {ranking[0].facts['players'][0]['name']}?")
    _others(reply, matches, 1)
    _pair_suggestions(reply, "match")


def _match_best(reply: Reply) -> None:
    matches = _meetings(reply)
    if not matches:
        return
    with_events = [m for m in matches if m.statsbomb_id is not None]
    if not with_events:
        reply.say("I cannot say who played best: there is no player data for this match.")
        result = match_facts(matches[0].id)[0]
        reply.say(writer.match_intro(result, reply.cite(result)))
        _pair_suggestions(reply, "match")
        return
    shown = with_events[:2]  # home and away in the covered season, unless the question named one of them
    for match in shown:
        result, ranking = match_facts(match.id, best=4)
        if len(shown) > 1:
            reply.say(f"**{match_name(match)}**, {day(match.date)}{writer.mark(reply.cite(result))}")
        else:
            reply.say(writer.match_intro(result, reply.cite(result)))
        if not ranking.facts["players"]:
            reply.say("Nobody has a rating for this match.")
            continue
        marker = reply.cite(ranking)
        reply.suggest(f"What are the strengths and weaknesses of {ranking.facts['players'][0]['name']}?")
        reply.say(writer.best_player(ranking, marker))
        reply.say(writer.best_players(ranking, marker, skip=1))
        reply.suggest(_match_question(match))
    reply.say("Ratings come from a fixed formula over event data, so they miss work away from the ball.")


def _predict(reply: Reply) -> None:
    home, away = reply.request.teams[:2]
    results = predict_fixture(home.query, away.query)
    if not results[0].ok:
        reply.say(results[0].detail)
        _pair_suggestions(reply, "predict")
        return
    forecast, why = results[0], results[1] if len(results) > 1 else None
    markers = reply.cite(forecast), reply.cite(why) if why else None
    reply.say(writer.prediction(forecast, why, markers))
    _pair_suggestions(reply, "predict")


# -------------------------------------------------------------------- definitions and methods ----
def _document(doc_id: str) -> ToolResult | None:
    """A reviewed passage by id, without loading an embedding model."""
    from nlp_engine.retrieval.documents import knowledge_documents, metric_documents

    found = next((d for d in (*knowledge_documents(), *metric_documents()) if d.id == doc_id), None)
    if found is None:
        return None
    return document_result({"id": found.id, "kind": found.kind, "title": found.title, "text": found.text, "link": found.link, "score": None})


_ABOUT_METRIC = {"glossary:xg": "xG", "glossary:xa": "xA", "glossary:key-pass": "key passes", "glossary:progressive": "progressive passes",
                 "glossary:finishing": "xG"}


def _glossary(reply: Reply) -> None:
    passage = _document(reply.request.topic or "")
    if passage is None:
        _unknown(reply)
        return
    reply.say(f"{passage.detail}{writer.mark(reply.cite(passage))}")
    topic = reply.request.topic or ""
    if topic in _ABOUT_METRIC:
        reply.suggest(f"Who has the most {_ABOUT_METRIC[topic]} in La Liga?")
    if topic.startswith("glossary:metric-"):
        reply.suggest(f"Top 10 players by {label_in_text(passage.title.removesuffix(' (player metric)'))}")
    reply.suggest("How do predictions work?", "What can the models not know?", "Which seasons do you cover?")


def _coverage(reply: Reply) -> None:
    result = data_coverage()
    reply.say(writer.coverage(result, reply.cite(result)))
    reply.suggest("Where does the data come from?", *START)


def _model_quality(reply: Reply) -> None:
    result = model_quality()
    if not result.ok:
        _problem(reply, result)
        return
    reply.say(writer.quality(result, reply.cite(result)))
    reply.suggest("What is log loss?", "What can the models not know?", "How are the models tested?")


def _unknown(reply: Reply) -> None:
    """Last resort: a passage that clearly fits, otherwise an honest "I did not understand"."""
    hits, note = _search(reply.request.text)
    if hits:
        for hit in hits:
            result = document_result(hit)
            marker = reply.cite(result)
            reply.say(f"**{hit['title']}**: {hit['text']}{writer.mark(marker)}")
        reply.say("This is the closest passage in the indexed documents.")
    else:
        reply.say("I did not understand that as a question I can answer from the football data.")
        if note:
            reply.say(note)
        reply.say("I can help with players, teams, league tables, matches, predictions and the meaning of statistics. "
                  f"{coverage_note()} {as_of()}")
    reply.suggest(*START)


def _search(text: str) -> tuple[list[dict], str]:
    from nlp_engine.retrieval.index import IndexNotBuilt, search

    if len(text.split()) < 2:
        return [], ""
    try:
        definitions = search(text, 1, kinds=("glossary", "method"), rerank=True)
        if definitions and definitions[0]["relevance"] >= RELEVANT_DEFINITION:
            return definitions, ""
        records = search(text, 1, kinds=("player", "team", "match"), rerank=True)
    except IndexNotBuilt as exc:
        return [], str(exc)
    except (OSError, ImportError) as exc:  # the embedding model is not on this machine and cannot be downloaded
        log.warning("Document search failed: %s", exc)
        return [], "Document search is not available at the moment, so only database questions can be answered."
    return [h for h in records if h["relevance"] >= RELEVANT_RECORD], ""


HANDLERS: dict[str, Callable[[Reply], None]] = {
    "greeting": _greeting, "help": _help, "thanks": _thanks, "injection": _injection, "betting": _betting, "outside": _outside,
    "unknown_name": _unknown_name, "compare_needs_second": _needs_second, "predict_needs_second": _needs_second,
    "player_profile": _player_profile, "player_strengths": _player_strengths, "player_metric": _player_metric,
    "similar_players": _similar, "scouting_report": _scouting, "compare_players": _compare_players, "top_players": _top_players,
    "team_form": _team_form, "team_overview": _team_form, "team_season": _team_season, "compare_teams": _compare_teams,
    "head_to_head": _head_to_head, "standings": _standings, "team_ranking": _team_ranking, "league_ranking": _league_ranking, "biggest_wins": _biggest_wins,
    "match_summary": _match_summary, "match_best": _match_best,
    "predict": _predict, "predict_default": _predict, "glossary": _glossary, "coverage": _coverage, "model_quality": _model_quality,
    "unknown": _unknown,
}

__all__ = ["HANDLERS", "Reply", "respond"]
