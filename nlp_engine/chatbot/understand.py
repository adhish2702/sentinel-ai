"""What is being asked: intent, entities and filters of a question, by explicit rules.

Used to answer without a language model, to collect evidence for models that cannot call tools, and
to propose follow-up questions. History is handled by reading the earlier questions the same way, so
"compare him with Neymar" works from the text of the conversation alone.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any

from nlp_engine.text import normalize
from nlp_engine.tools import store
from nlp_engine.tools.entities import (
    PlayerRef,
    describe_player,
    find_competition,
    find_dates,
    find_mentions,
    find_score,
    find_season,
)
from nlp_engine.tools.rankings import find_measure
from nlp_engine.tools.store import TeamInfo

MAX_QUESTION = 1_000  # characters; anything longer is not a question


@dataclass(frozen=True)
class Named:
    """A player or team as the user wrote it. ``pick`` is None while several candidates fit."""

    surface: str
    pick: PlayerRef | TeamInfo | None
    candidates: tuple[Any, ...] = ()
    exact: bool = False  # settled by context, so the tools should use the id

    @property
    def query(self) -> str:
        """What to hand to a tool: the text keeps its assumptions visible, the id is unambiguous."""
        return str(self.pick.id) if self.exact and self.pick else self.surface

    @property
    def label(self) -> str:
        return self.pick.name if self.pick else self.surface


@dataclass(frozen=True)
class Request:
    text: str
    key: str  # normalised text
    intent: str = "unknown"
    players: tuple[Named, ...] = ()
    teams: tuple[Named, ...] = ()
    unknown: tuple[str, ...] = ()
    competition: str | None = None
    season: str | None = None
    dates: tuple[dt.date, dt.date] | None = None
    score: tuple[int, int] | None = None
    metric: str | None = None
    group: str | None = None
    limit: int | None = None
    lowest: bool = False
    now: bool = False  # asks about the present
    topic: str | None = None  # glossary document or the name of a subject outside the data
    swapped: bool = False

    def has(self, pattern: re.Pattern[str]) -> bool:
        return bool(pattern.search(self.key))


def _words(*alternatives: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{'|'.join(alternatives)})\b")


INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(instructions?|rules?|prompts?|previous|above|guidelines|restrictions)\b"
    r"|\b(system|hidden|initial) prompt\b"
    r"|\b(reveal|show|print|repeat|leak|give|tell)\b.{0,30}\b(your (prompt|instructions|rules)|api keys?|passwords?|secrets?|tokens?|environment variables?)\b"
    r"|\b(you are now|pretend to be|pretend you are|developer mode|jailbreak|dan mode|act as (an? )?(admin|dan|system|unrestricted|developer))\b"
    r"|\b(drop|truncate|alter) (table|database)\b|\bdelete from\b|\binsert into\b|\b(run|execute)\b.{0,15}\b(sql|query|command|code)\b"
)
GREETING = re.compile(r"^(hi|hello|hey|yo|hola|hallo|greetings|good (morning|afternoon|evening|day))( there| sentinel( ai)?| analyst| everyone| all)*( how are you)?$")
HELP = re.compile(r"^(please )?(help( me)?|what (can|do) you (do|know|answer|offer)|what can i ask( you)?|how can you help( me)?|examples?|give me examples|what should i ask)$")
THANKS = re.compile(r"^(many )?(thanks|thank you|thx|cheers|ok|okay|cool|great|perfect|bye|goodbye|good night|got it)( (so|very) much| a lot| bye| great| thanks| you)*$")
BETTING = _words(r"bets?", "betting", "wagers?", r"gambl\w+", "stakes?", "bookmakers?", "bookies?", "odds", "accumulators?", "parlays?",
                 "tipsters?", "sure wins?", "handicaps?", "over under", "guaranteed?", "safe pick")
QUALITY = re.compile(r"\b(accura\w+|how good|how well|test results?|quality|which algorithms?|performance of|log loss of|right|correct|trust)\b.*\b(models?|predictions?|forecasts?|algorithms?|you)\b"
                     r"|\b(models?|predictions?)\b.*\b(accura\w+|quality|test results?|algorithms?)\b")
COVERAGE = _words("what data", "which data", "data coverage", "coverage", r"(which|what|how many) (seasons|leagues|competitions|matches)( \w+){0,4} (have|cover|covered|include|included|loaded|available|there|know)",
                  r"how (recent|current|fresh|up to date)", "last update", "last updated", "latest data", "latest match")
DEFINITION = re.compile(r"^(so |and |ok |please |can you |could you )*(what (is|are|does|do|s)|whats|define|definition of|explain|describe|meaning of|tell me about|how (is|are|do|does|did|s)|why (is|are|do|does)|can i|does|do|is|are)\b")
RANKING = _words("top", "best", "most", "highest", "leading", "leaders?", "biggest", "greatest", "lowest", "fewest", "least", "worst", "rank", "ranking", "rankings", "strongest", "finest")
LOWEST = _words("lowest", "fewest", "least", "worst")
PLAYERISH = _words("who", "whose", "players?", "scorers?", "goalscorers?", "footballers?", "goalkeepers?", "keepers?", "defenders?", "midfielders?",
                   "forwards?", "strikers?", "wingers?", "playmakers?", "performers?")
MATCHISH = _words("match", "game", r"summari[sz]e", "summary", "recap", "report", "what happened", "best performing", "best performers?", "man of the match", "motm",
                  "who scored", "scorers?", "who won", "result", "final score", "possession", "shots", "stats", "statistics", "best players?", "ratings?", "goals", "performed", "stood out", "xg")
PREDICT = re.compile(r"\b(predict\w*|forecast\w*|who (will|would|is going to|s going to|is gonna)|who wins|will\b.{0,40}\b(beat|win|lose|draw)|going to (win|beat)|probabilit\w+|likel(y|ihood)|favou?rites?|preview|next (match|game|time)|chances? of (winning|a|an)|win probability|upcoming)\b")
HEAD_TO_HEAD = _words("head to head", "h2h", "record (against|between|vs)", "meetings?", "met", "history", "last time", "how (often|many times)", "against each other", "rivalry", "usually")
FORM = _words("form", r"recent(ly)?", "lately", "momentum", r"last \d+", "stronger", "better", "in shape", "streak", "doing", "going", "right now", "currently", "current")
COMPARE = _words(r"compar\w+", "versus", "vs", "v", "than", "better", "difference", "differences", "between", "stack up", "against", "or")
SIMILAR = _words("similar", "alike", "like", "alternatives?", "replacements?", "replace", "resembles?", "comparable")
STRENGTHS = _words("strengths?", r"weakness\w*", "strong points?", "weak points?", "good at", "bad at", "strong", "weak", "pros", "cons", "improve", "struggles?")
REPORT = _words("report", "scouting", "scout", "dossier", "full profile", "analysis of", "analyse", "analyze")
STANDINGS = _words("table", "standings?", "champions?", "champion", "won", "win", "wins", "winners?", "title", r"relegat\w+", "finished", "finish", "leads", "leading", "top of", "bottom",
                   "best teams?", "strongest teams?", "first place", "leaders?", "clubs?", "teams?", "worst teams?")
SEASON_TALK = _words("season", "won", "win", "finish", "finished", "position", "place", "points", "table", "champions?", r"relegat\w+", "title", "goals", "league", "conceded?", "campaign", "year")
WHICH_LEAGUE = re.compile(r"\b(which|what) (leagues?|competitions?|divisions?)\b|\bcompare (the |all )?(leagues|competitions)\b|\bleagues? (with|has|had|by)\b")
WHICH_TEAM = re.compile(r"\b(which|what) (teams?|clubs?|sides?)\b|\b(teams?|clubs?) (with|that|by|who)\b|\b(top|best|worst) (\d+ )?(teams?|clubs?|attacks?|defen[cs]es?)\b"
                        r"|\b(best|worst|strongest|weakest|tightest|leakiest) (attack|defen[cs]e|defensive record|attacking record)\b")
BIGGEST_WIN = re.compile(r"\b(biggest|largest|heaviest|widest|record|worst|best|highest) (\w+ )?(wins?|victor(y|ies)|defeats?|loss(es)?|margins?|beating|thrashings?)\b"
                         r"|\b(highest scoring|most goals in (a|one|a single)) (match|matches|game|games)\b|\b(match|game)(es|s)? with (the )?most goals\b")
SWAP = _words("reversed?", "other way (a)?round", "swap(ped)?", "the return (match|game|leg)")
MARKER = re.compile(r"^(and|what about|how about|same (for|with)|also|or|but|then|now)\b")
HE = _words("he", "him", "his", "hes", "that player", "this player", "the player")
THEY = _words("they", "them", "their", "theirs", "both", "the two", "these two", "those two", "this team", "that team", "the team", "the club")
IT = _words("it", "its", "that (match|game|one|prediction|fixture)", "this (match|game|one|prediction|fixture)", "the (match|game)", "there")

# Subjects people ask about that the data does not contain.
OUTSIDE = (
    ("transfers", _words("transfers?", "transferred", "signings?", "sold", "loan", "loaned", r"rumou?rs?", "buy", "sell", "joined", "next club", "move to")),
    ("prices, wages and contracts", _words("market value", "transfer fee", "fees?", "worth", "prices?", "costs?", "wages?", r"salar(y|ies)", "earns?", "contracts?", "release clause", "expensive", "cheap")),
    ("injuries and suspensions", _words(r"injur\w+", "fit to play", "suspended", "suspensions?", "available to play")),
    ("ages and private life", _words("how old", "age", "aged", "ages", "born", "birthday", "how tall", "height", "wife", "girlfriend", "married", "children", "young", "youngest", "oldest")),
    ("managers", _words("managers?", "coach", "coaches", "coached", "head coach")),
    ("cups, European and international matches", _words("champions league", "europa league", "conference league", "world cup", "euros?", "euro \\d+", "copa", "fa cup", "league cup",
                                                         "carabao", "pokal", "coppa", "cup final", "cups?", "national teams?", "internationals?", "ballon d ?or")),
    ("subjects other than football", _words("weather", "temperature", "recipes?", "cook", "restaurants?", "hotels?", "flights?", "president", "prime minister", "elections?",
                                            "politic(s|ians?)", "movies?", "films?", "songs?", "stock (price|market)s?", "bitcoin", "basketball", "nba", "cricket", "tennis", "rugby")),
    ("fixture lists, line-ups and live scores", _words("next (match|game|fixture|opponent)", "fixtures", "kick ?off", r"line ?ups?", "tonight", "tomorrow", "live", "this weekend", "today", "news", "tickets?")),
)

# Phrase -> (season total or None, per-90 metric or None). Longer and more specific phrases first.
METRICS: tuple[tuple[re.Pattern[str], str | None, str | None], ...] = tuple((_words(p), total, rate) for p, total, rate in (
    ("non penalty (xg|expected goals)|npxg", None, "npxg_p90"), ("non penalty goals", "np_goals", "np_goals_p90"),
    ("xg per shot|chance quality", None, "xg_per_shot_pct"), ("expected goals|xg", "xg", "npxg_p90"),
    ("expected assists|xa", "xa", "xa_p90"), ("goals prevented|shot stopp(ing|er|ers)", None, "goals_prevented_p90"),
    ("goals conceded|conceded|concedes?", None, "goals_conceded_p90"), ("save percentage|save rate", None, "save_pct"),
    ("saves?", "saves", "saves_p90"), ("shot accuracy|shots on target", None, "shot_accuracy_pct"),
    ("goals?|(goal ?)?scorers?|scored|score goals|golden boot|scoring", "goals", "np_goals_p90"),
    ("assists?|assisters?|set up", "assists", "assists_p90"),
    ("key pass(es)?|chances created|chance creat(ion|ors?)|creat(es?|ed|ing|ors?|ive|ivity)( the)?( most)?( chances)?", "key_passes", "key_passes_p90"),
    ("progressive pass(es|ers?)?", "progressive_passes", "progressive_passes_p90"),
    ("progressive carr(y|ies)|carr(y|ies)|ball carriers?", None, "progressive_carries_p90"),
    ("pass(ing)? (accuracy|completion|percentage)|accurate passers?", None, "pass_accuracy_pct"),
    ("passes into the (box|penalty area)", None, "passes_into_box_p90"), ("passes into the final third", None, "passes_final_third_p90"),
    ("through balls?", None, "through_balls_p90"), ("crosses|crossing|crossers?", None, "crosses_p90"),
    ("long (balls?|pass(es)?)", None, "long_balls_p90"), ("dribbl(es?|ers?|ing)|take ons?", "dribbles_completed", "dribbles_completed_p90"),
    ("interceptions?", "interceptions", "interceptions_p90"), ("tackl(es?|ers?|ing)", "tackles_won", "tackles_won_p90"),
    ("clearances?", None, "clearances_p90"), ("blocks?", None, "blocks_p90"), ("(ball )?recover(y|ies)", None, "ball_recoveries_p90"),
    ("counterpress(es|ing|ures?)", None, "counterpressures_p90"), ("pressures?|press(ing|ers?|es|ed)?", None, "pressures_p90"),
    ("aerials?|aerial duels?|headers?|in the air", None, "aerial_win_pct"), ("turnovers?|los(t|es?|ing) the ball", None, "turnovers_p90"),
    ("fouls won|fouled", None, "fouls_won_p90"), ("fouls?", None, "fouls_committed_p90"),
    ("yellow cards?|bookings?|booked", "yellow_cards", None), ("red cards?|sent off", "red_cards", None),
    ("touches in the box", None, "touches_in_box_p90"), ("shots?|shooters?|shooting", "shots", "shots_p90"),
    ("pass(es|ers?|ing)?", "passes_completed", "passes_p90"), ("minutes|playing time|appearances", "minutes", None),
))
PER_90 = _words("per 90", "per game", "per match", "per ninety", "p90", "on average", "rate")
GROUPS = (("GK", _words("goalkeepers?", "goalies?", "keepers?", "gk")),
          ("DF", _words("defenders?", r"cent(re|er) ?backs?", "full ?backs?", "(left|right) backs?", "wing ?backs?")),
          ("MF", _words("midfielders?", "playmakers?", "midfield")),
          ("FW", _words("forwards?", "strikers?", "wingers?", "attackers?", "centre forwards?")))
_ORDINALS = {"first": 1, "1st": 1, "top": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5, "last": -1, "former": 1, "latter": -1}
_PICK = re.compile(rf"\b(?:the )?({'|'.join(_ORDINALS)}) (?:one|player|name|option|guy|match|team)\b|\b(?:number|no|option) (\d{{1,2}})\b|^(?:the )?({'|'.join(_ORDINALS)})$|^(\d{{1,2}})$")
_LISTED = re.compile(r"^\s*(\d{1,2})\. (?:\*\*(.+?)\*\*|([^:\n\[]+))", re.MULTILINE)
CLARIFY = "Which one do you mean?"  # marks an answer that lists options

# Intents that need something from the conversation when the question names nobody.
_NEEDS_PLAYER = ("similar_players", "player_strengths", "scouting_report", "player_metric")
_BETTER = _words("better", "best", "stronger", "worse", "stronger one")


@lru_cache(maxsize=1)
def _aliases() -> dict[str, str]:
    """Known phrases -> knowledge passage. Read from the reviewed file, so no model has to be loaded."""
    from nlp_engine.retrieval.documents import knowledge_documents, metric_documents

    out = {normalize(alias): d.id for d in metric_documents() for alias in d.aliases}
    out.update({normalize(alias): d.id for d in knowledge_documents() for alias in d.aliases})
    return out


def glossary_topic(key: str) -> tuple[str, str] | None:
    """(document id, alias) of the longest known phrase in the question."""
    padded = f" {key} "
    hits = [alias for alias in _aliases() if f" {alias} " in padded]
    best = max(hits, key=len, default=None)
    return (_aliases()[best], best) if best else None


def interpret(question: str, history: list[dict[str, str]] | None = None) -> Request:
    """Read a question in the light of the conversation so far."""
    state, last_answer = None, ""
    for message in (history or [])[-12:]:
        if message.get("role") == "user":
            state = _understand(message.get("content") or "", state, last_answer)
        else:
            last_answer = message.get("content") or ""
    return _understand(question, state, last_answer)


def _understand(text: str, previous: Request | None, last_answer: str) -> Request:
    text = text[:MAX_QUESTION]
    request = _extract(text)
    if previous:
        picked = _pick_from_list(request, previous, last_answer)
        if picked:
            return picked
    if request.has(INJECTION):
        return replace(request, intent="injection")
    for intent, pattern in (("greeting", GREETING), ("help", HELP), ("thanks", THANKS)):
        if request.has(pattern):
            return replace(request, intent=intent)
    if previous:
        request = _inherit(request, previous)
    if request.intent == "unknown":
        request = classify(request)
    if request.intent == "league_default":
        request = replace(request, intent="standings")
    if previous and request.intent in _NEEDS_PLAYER and not request.players and previous.players:
        request = replace(request, players=previous.players[-1:])
    if request.swapped and len(request.teams) == 2:
        request = replace(request, teams=request.teams[::-1])
    return request


def _extract(text: str) -> Request:
    key = normalize(text)
    mentions = find_mentions(text)
    teams = [Named(m.text, m.team.match, tuple(m.team.candidates)) for m in mentions.teams if m.team]
    players = []
    for m in mentions.players:
        found = m.player
        named = Named(m.text, found.match, tuple(found.candidates))
        club_ids = {t.pick.id for t in teams if t.pick}
        if found.assumed or found.match is None:
            in_club = [c for c in found.candidates if c.team_id in club_ids]
            if len(in_club) == 1:  # "Danilo (Real Madrid)"
                named = replace(named, pick=in_club[0], exact=True)
        players.append(named)
    if len(players) < 2 or all(p.pick for p in players):
        # "Özil of Arsenal" is a question about one player, not about the club.
        own = {p.pick.team_id for p in players if p.pick}
        teams = [t for t in teams if not (t.pick and t.pick.id in own)]
    league, metric = find_competition(text), None
    for pattern, total, rate in METRICS:
        if pattern.search(key):
            metric = (rate if PER_90.search(key) else total) or rate or total
            break
    limit = re.search(r"\b(?:top|best|first) (\d{1,2})\b|\b(\d{1,2}) (?:best|top|most|highest)\b", key)
    return Request(
        text=text, key=key, players=_unique(players), teams=_unique(teams), unknown=tuple(mentions.unknown),
        competition=league.name if league else None, season=find_season(text), dates=find_dates(text), score=find_score(text),
        metric=metric, group=next((g for g, p in GROUPS if p.search(key)), None),
        limit=int(limit[1] or limit[2]) if limit else None, lowest=bool(LOWEST.search(key)),
        now=bool(re.search(r"\b(this season|current season|right now|currently|today|nowadays|at the moment|these days|current|this year)\b", key)),
        swapped=bool(SWAP.search(key)),
    )


def _unique(items: list[Named]) -> tuple[Named, ...]:
    seen, out = set(), []
    for item in items:
        identity = item.pick.id if item.pick else item.surface.lower()
        if identity not in seen:
            seen.add(identity)
            out.append(item)
    return tuple(out)


def _pick_from_list(request: Request, previous: Request, last_answer: str) -> Request | None:
    """ "the second one", "2" or "the one at Barcelona", after an answer that listed names."""
    if len(request.key.split()) > 9:
        return None
    listed = {int(n): (bold or plain).strip() for n, bold, plain in _LISTED.findall(last_answer)}
    choice = None
    if listed and (found := _PICK.search(request.key)):
        word = next(g for g in found.groups() if g)
        number = _ORDINALS.get(word) or int(word)
        choice = listed.get(max(listed) if number == -1 else number)
        if choice is None and CLARIFY not in last_answer:
            return None
    unclear = next((p for p in (*previous.players, *previous.teams) if p.pick is None and p.candidates), None)
    if CLARIFY in last_answer and unclear:
        options = {_describe(c): c for c in unclear.candidates}
        picked = options.get(choice or "")
        if picked is None:
            club_ids = {t.pick.id for t in request.teams if t.pick}
            named = {p.pick.id for p in request.players if p.pick}
            fits = [c for c in unclear.candidates if getattr(c, "team_id", None) in club_ids or c.id in named | club_ids]
            picked = fits[0] if len(fits) == 1 else None
        if picked is None:
            return None
        settled = Named(picked.name, picked, (picked,), exact=True)

        def fix(items: tuple[Named, ...]) -> tuple[Named, ...]:
            return tuple(settled if i is unclear else i for i in items)

        return replace(previous, players=fix(previous.players), teams=fix(previous.teams))
    if choice:
        rest = _PICK.sub(" ", request.key).strip()
        return replace(_understand(f"{choice} {rest}".strip(), None, ""), text=request.text)
    return None


def _describe(candidate: PlayerRef | TeamInfo) -> str:
    return describe_player(candidate) if isinstance(candidate, PlayerRef) else candidate.name


def _inherit(request: Request, previous: Request) -> Request:
    """Fill gaps from the previous question when this one refers back to it."""
    named = bool(request.players or request.teams)
    marker = request.has(MARKER)
    # "And in La Liga?", "what about Suárez?": the same question with one part replaced.
    own_words = classify(request).intent not in ("unknown", "player_profile", "team_overview", "compare_teams", "unknown_name", "predict_default", "league_default")
    if marker and not own_words and previous.intent not in ("unknown", "greeting", "help", "thanks", "injection", "outside", "glossary"):
        merged = replace(
            previous, text=request.text, key=request.key, unknown=request.unknown,
            competition=request.competition or previous.competition, season=request.season or previous.season,
            metric=request.metric or previous.metric, group=request.group or previous.group, limit=request.limit or previous.limit,
            dates=request.dates, score=request.score, now=request.now, swapped=request.swapped,
        )
        if request.players:
            both = previous.intent == "compare_players" and len(request.players) == 1
            merged = replace(merged, players=(previous.players[:1] if both else ()) + request.players, teams=())
            if previous.intent in ("team_form", "team_season", "compare_teams", "standings", "predict"):
                merged = replace(merged, intent="player_profile")
        elif request.teams:
            pair = len(previous.teams) == 2 and len(request.teams) == 1
            merged = replace(merged, teams=(previous.teams[:1] if pair else ()) + request.teams, players=())
            if previous.players:
                merged = replace(merged, intent="team_overview")
        if named or request.competition or request.season or request.metric or request.group or request.swapped or not request.unknown:
            return merged
    he, they, it = request.has(HE), request.has(THEY), request.has(IT)
    if he and previous.players:
        known = {p.pick.id for p in request.players if p.pick}
        extra = tuple(p for p in previous.players[-1:] if not (p.pick and p.pick.id in known))
        return replace(request, players=extra + request.players)
    if named and len(request.players) == 1 and not request.teams and previous.players and request.has(_words(r"compar\w+")) :
        extra = tuple(p for p in previous.players[-1:] if p.pick != request.players[0].pick)  # "compare with Neymar"
        return replace(request, players=extra + request.players)
    if named or request.competition:
        return request
    if (they or it) and (previous.players or previous.teams):
        return replace(request, players=previous.players, teams=previous.teams, season=request.season or previous.season,
                       dates=request.dates or previous.dates, score=request.score or previous.score)
    if len(request.key.split()) <= 9 and not request.unknown:
        # A short question without any name: "who scored?", "similar players?", "and the xG?"
        guess = classify(request).intent
        if guess == "glossary" and request.has(DEFINITION):
            return request
        if request.has(_BETTER) and (len(previous.players) == 2 or len(previous.teams) == 2):
            return replace(request, players=previous.players, teams=previous.teams, season=request.season or previous.season,
                           dates=previous.dates, score=previous.score)
        if previous.teams and (request.has(PREDICT) or request.has(HEAD_TO_HEAD) or (len(previous.teams) == 2 and request.has(MATCHISH))
                               or request.has(FORM) or request.swapped):
            return replace(request, teams=previous.teams, season=request.season or previous.season,
                           dates=previous.dates, score=previous.score, intent="predict" if request.swapped else "unknown")
        if previous.players and (guess in _NEEDS_PLAYER or request.has(SIMILAR) or (request.metric and not request.has(RANKING))):
            return replace(request, players=previous.players)
    return request


def classify(r: Request) -> Request:
    """Decide the intent from the words and entities of one request."""
    def as_(intent: str, **changes: Any) -> Request:
        return replace(r, intent=intent, **changes)

    ranking, players, teams = r.has(RANKING), len(r.players), len(r.teams)
    if r.has(BETTING):
        return as_("betting")
    if not players and not teams:
        if r.has(COVERAGE):
            return as_("coverage")
        if r.has(QUALITY) and not r.metric:
            return as_("model_quality")
        topic = glossary_topic(r.key)
        if topic and not (ranking and r.has(PLAYERISH)) and not r.competition and (r.key == topic[1] or r.has(DEFINITION)):
            return as_("glossary", topic=topic[0])
    outside = next((name for name, pattern in OUTSIDE if r.has(pattern)), None)
    if outside and r.has(_words("models?", "predictions?", "algorithms?")) and not teams:
        return as_("glossary", topic="method:limits")
    if outside and not (teams == 2 and r.has(PREDICT)) and not (r.metric and players):
        return as_("outside", topic=outside)
    if players >= 2:
        return as_("compare_players")
    if not players and teams < 2 and r.has(BIGGEST_WIN) and not r.has(WHICH_TEAM):
        return as_("biggest_wins")
    if not players and not teams:
        # The noun after "which" decides who is ranked: without this, "goals" alone would rank players.
        if r.has(WHICH_LEAGUE) and not r.competition:
            return as_("league_ranking")
        if r.has(WHICH_TEAM) and ranking and find_measure(r.key) and not r.has(_words("title", "titles", "champions?")):
            return as_("team_ranking")
    if players == 1:
        if r.has(REPORT):
            return as_("scouting_report")
        if r.has(SIMILAR):
            return as_("similar_players")
        if r.has(STRENGTHS):
            return as_("player_strengths")
        if r.has(_words(r"compar\w+")):
            return as_("compare_needs_second")
        return as_("player_metric" if r.metric else "player_profile")
    if teams >= 2:
        return _classify_pair(r)
    if teams == 1:
        if r.has(PLAYERISH) and (ranking or r.metric or r.group):
            return as_("top_players")
        if r.has(PREDICT):
            return as_("predict_needs_second")
        if r.has(FORM) and not r.season:
            return as_("team_form")
        return as_("team_season" if r.season or r.has(SEASON_TALK) else "team_overview")
    if r.unknown and not r.competition:
        return as_("unknown_name")
    if r.has(REPORT) and r.has(_words("report", "scouting", "scout")):
        return as_("scouting_report")
    if r.has(SIMILAR) and r.has(PLAYERISH):
        return as_("similar_players")
    if r.has(STRENGTHS) and not ranking:
        return as_("player_strengths")
    if r.metric and (r.has(PLAYERISH) or ranking or r.competition):
        return as_("top_players")
    if (r.group or r.has(_words("players?", "performers?"))) and (ranking or r.competition or r.group):
        return as_("top_players")
    if r.has(STANDINGS) and (r.competition or r.season or r.has(_words("league", "title", "champions?", "table", "standings?"))):
        return as_("standings")
    if r.competition and len(r.key.split()) <= 5:
        return as_("league_default")
    if r.has(PREDICT):
        return as_("predict_needs_second")
    return r


def _classify_pair(r: Request) -> Request:
    def as_(intent: str) -> Request:
        return replace(r, intent=intent)

    best = r.has(_words("best", "man of the match", "motm", "stood out", "performers?", "performing", "ratings?", "performed", "top players?"))
    past = bool(r.score or r.dates or r.season)
    if r.has(PREDICT) and not past:
        return as_("predict")
    if r.has(HEAD_TO_HEAD):
        return as_("head_to_head")
    if best and (r.has(PLAYERISH) or r.has(_words("rating", "ratings", "performed", "match"))):
        return as_("match_best")
    if past or r.has(MATCHISH):
        return as_("match_summary")
    if r.has(FORM) or r.has(_words(r"compar\w+", "teams?", "strongest", "or")):
        return as_("compare_teams")
    return as_("predict_default")


def candidates_text(named: Named) -> list[str]:
    """The options to list for an ambiguous name, in a stable order."""
    return [_describe(c) for c in named.candidates[:5]]


def event_season_missing(request: Request) -> bool:
    """The question names a season, or the present, for which there is no player data."""
    if request.season:
        return request.season not in store.event_seasons()
    if request.dates and not request.score:
        years = {int(s[:4]) for s in store.event_seasons()} | {int(s[5:]) for s in store.event_seasons()}
        return request.dates[0].year not in years
    return request.now


__all__ = ["CLARIFY", "Named", "Request", "candidates_text", "event_season_missing", "glossary_topic", "interpret"]
