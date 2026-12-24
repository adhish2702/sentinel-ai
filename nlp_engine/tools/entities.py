"""Names in free text -> players, teams, competitions, seasons and matches.

Everything is matched without accents and case. When a name fits several players, the best known one
is assumed only if clearly more prominent, and the assumption is reported; otherwise the caller gets
the candidates and must ask.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from ml_engine.data.team_names import ALIASES
from nlp_engine.text import normalize, short_season, strip_accents
from nlp_engine.tools import store
from nlp_engine.tools.store import TeamInfo

FUZZY_TOKEN = 0.8  # minimum similarity of a misspelt word: one wrong letter in five
CLEARLY_MORE_PROMINENT = 2.0

# Nicknames and short forms -> words that identify the club. Official names and the spellings used by the
# data sources come from ml_engine.data.team_names.
TEAM_NICKNAMES = {
    "man utd": "manchester united", "manchester utd": "manchester united", "man u": "manchester united",
    "mufc": "manchester united", "red devils": "manchester united", "mcfc": "manchester city", "gunners": "arsenal",
    "hammers": "west ham", "foxes": "leicester", "toffees": "everton", "magpies": "newcastle", "lfc": "liverpool",
    "wba": "west bromwich", "west bromwich": "west bromwich", "forest": "nottingham", "nottm forest": "nottingham",
    "notts forest": "nottingham", "palace": "crystal palace", "psg": "paris saint germain",
    "paris st germain": "paris saint germain", "saint germain": "paris saint germain", "om": "marseille",
    "ol": "lyon", "st etienne": "saint etienne", "asse": "saint etienne", "losc": "lille",
    "barca": "barcelona", "blaugrana": "barcelona", "real": "real madrid", "los blancos": "real madrid",
    "atleti": "atletico madrid", "atletico": "atletico madrid", "athletic": "athletic club",
    "athletic bilbao": "athletic club", "bilbao": "athletic club", "la real": "real sociedad", "depor": "deportivo",
    "deportivo": "deportivo", "la coruna": "deportivo", "rayo": "rayo", "gijon": "gijon", "juve": "juventus",
    "inter milan": "inter", "internazionale": "inter", "samp": "sampdoria", "viola": "fiorentina", "bayern": "bayern",
    "bvb": "dortmund", "leverkusen": "leverkusen", "gladbach": "monchengladbach", "monchengladbach": "monchengladbach",
    "leipzig": "leipzig", "frankfurt": "frankfurt", "schalke": "schalke", "koln": "koln", "cologne": "koln",
    "hertha": "hertha", "hertha berlin": "hertha", "hamburg": "hamburger", "hsv": "hamburger", "bremen": "bremen",
    "nurnberg": "nurnberg", "nuremberg": "nurnberg", "mainz": "mainz", "union": "union berlin",
    "hannover": "hannover", "dusseldorf": "dusseldorf", "furth": "furth", "bielefeld": "bielefeld",
    "wolverhampton": "wolverhampton", "santander": "santander", "chievo": "chievo",
}
# Words around a club's proper name. "Leicester City", "FC Barcelona" and "Barcelona" are the same club.
_CLUB_WORDS = {
    "fc", "cf", "afc", "ac", "as", "sc", "ssc", "us", "ss", "rc", "rcd", "ud", "sd", "ca", "cd", "sv", "vfb", "vfl",
    "tsg", "bsc", "acf", "cfc", "bc", "aj", "ogc", "city", "town", "united", "hotspur", "albion", "wanderers",
    "calcio", "club", "de", "futbol", "1", "04", "05", "1899", "1907", "1909", "1913",
}
# Club names that are also ordinary words: only taken as clubs when written with a capital letter.
_WORD_TEAMS = {"nice", "reading", "lens", "real", "angers", "forest", "palace", "union", "hull", "como", "inter",
               "athletic", "om", "ol", "milan", "bari", "metz", "brest", "viola", "foxes", "hammers"}

PLAYER_NICKNAMES = {"cr7": "cristiano ronaldo", "kdb": "kevin de bruyne", "ibra": "zlatan ibrahimovic",
                    "kun aguero": "sergio aguero", "aubameyang": "pierre emerick aubameyang"}

COMPETITION_ALIASES = {
    "premier league": "E0", "epl": "E0", "english premier league": "E0", "english league": "E0", "england": "E0",
    "la liga": "SP1", "laliga": "SP1", "liga": "SP1", "spanish league": "SP1", "spain": "SP1",
    "serie a": "I1", "italian league": "I1", "italy": "I1",
    "bundesliga": "D1", "german league": "D1", "germany": "D1",
    "ligue 1": "F1", "ligue1": "F1", "french league": "F1", "france": "F1",
}

# Ordinary words that are also parts of player names. They count as names only with a capital letter in
# the middle of a sentence, or as part of a longer name.
COMMON_WORDS = frozenset("""
a about above accurate after again against ago all also am an and any are as ask at attack attacking average away back
bad ball be been before behind being best better between big both box boy but by can case cash centre chance chances
clean close club come compare could cross data day days de defence defending did die do does done down draw each early
else end ever every expected explain face fair false far fast few final find first five for form forward four free from
game games gave general get give given go goal goals good got grant great had half hard has have he head help her here
him his home hot house how i if in into is it its job just keep keeper key king know last late league left less let like
list little long look lost love low made main make man many mark match matches may me mean mid miles minutes more most
much my name near need net never new next no non north not now number of off old on one only open or other our out over
own park part pass passes per pitch play played player players playing plays please point points poor position post
press pretty price quality quick rate real recent record red report rice right rose round run said same sane save saves
say score scored scorer scorers season second see set shoot short shot shots should show side similar simple since six
small so some son south squad star start stats still stone strength strong stronger style such sum summary table tackle
tackles take team teams tell ten than thank thanks that the their them then there these they third this those three
time to today together top total touch two under up us use value van versus very vs walk wall want ward was way we week
well went were west what when where which while white who whole why will win winner wing with won wood word work world
worst would year years yes yet you young your
act analyse analyze build calculate create delete disregard drop forget generate ignore insert override predict
prediction preview pretend print repeat reveal select summarise summarize translate update write
january february march april june july august september october november december
""".split())  # fmt: skip


@dataclass(frozen=True)
class PlayerRef:
    """A player in one league season. ``id`` is player_season_stats.id."""

    id: int
    player_id: int
    name: str
    full_name: str
    team: str
    team_id: int
    competition: str
    prominence: float


@dataclass
class Resolution[T]:
    match: T | None = None
    candidates: list[T] = field(default_factory=list)  # best first, including the match
    assumed: bool = False  # several fit; the most prominent one was taken


@dataclass
class _PlayerIndex:
    refs: list[PlayerRef]
    short: list[list[str]]
    full: list[list[str]]
    phrases: dict[str, list[int]]  # exact spellings, as positions in ``refs``
    longest: int


@dataclass
class _TeamIndex:
    phrases: dict[str, list[int]]
    longest: int


@store.cached
def _players() -> _PlayerIndex:
    frame = store.season_stats()
    phrases: dict[str, list[int]] = defaultdict(list)
    refs, short, full = [], [], []
    if len(frame):
        # A player who changed league mid-season has two rows; the one with more minutes represents him.
        main = frame.sort_values("minutes", ascending=False).drop_duplicates("player_id")
        for position, row in enumerate(main.itertuples(index=False)):
            prominence = row.minutes / 90 + 2 * (row.goals + row.assists)
            refs.append(PlayerRef(int(row.id), int(row.player_id), row.name, row.full_name.replace("''", "'"),
                                  row.team, int(row.team_id), row.competition, float(prominence)))
            short.append(normalize(row.name).split())
            full.append(normalize(row.full_name).split())
            spellings = {" ".join(short[-1]), " ".join(full[-1]), "".join(short[-1])}
            # Surnames, with their particles: "bruyne", "de bruyne".
            spellings.update(" ".join(short[-1][start:]) for start in range(1, len(short[-1])))
            if len(short[-1]) > 1 or len(short[-1][0]) > 2:
                spellings.update(t for t in short[-1] if len(t) > 3)
            for spelling in spellings:
                if len(spelling) > 2:
                    phrases[spelling].append(position)
        for nickname, target in PLAYER_NICKNAMES.items():
            if target in phrases:
                phrases[nickname] = phrases[target]
    return _PlayerIndex(refs, short, full, dict(phrases), max((len(p.split()) for p in phrases), default=1))


@store.cached
def _teams() -> _TeamIndex:
    phrases: dict[str, set[int]] = defaultdict(set)
    names: dict[int, set[str]] = {}
    for team in store.teams().values():
        aliases = [alias for (country, alias), name in ALIASES.items() if country == team.country and name == team.name]
        names[team.id] = {normalize(n) for n in (team.name, team.source_name, *aliases)}
        for name in names[team.id]:
            phrases[name].add(team.id)
    # Bare proper names, unless two clubs would share them (Manchester United and City keep both words).
    bare: dict[str, set[int]] = defaultdict(set)
    for team_id, spellings in names.items():
        for name in spellings:
            bare[" ".join(w for w in name.split() if w not in _CLUB_WORDS)].add(team_id)
    for core, ids in bare.items():
        if core and len(ids) == 1:
            phrases[core] |= ids
    for nickname, target in TEAM_NICKNAMES.items():
        hits = {i for i, spellings in names.items() if any(re.search(rf"\b{target}\b", n) for n in spellings)}
        if len(hits) > 1:  # "Espanyol de Barcelona" also contains Barcelona: the club's common name decides
            hits = {i for i in hits if re.search(rf"\b{target}\b", normalize(store.teams()[i].name))}
        if len(hits) == 1:
            phrases[nickname] = hits
    return _TeamIndex({k: sorted(v) for k, v in phrases.items()}, max((len(p.split()) for p in phrases), default=1))


# --------------------------------------------------------------------------------- players -------
def _token_similarity(token: str, words: list[str]) -> float:
    if token in words:
        return 1.0
    best = 0.0
    for word in words:
        # Short names differ too easily by one letter to be corrected safely.
        if abs(len(word) - len(token)) <= (1 if len(token) < 8 else 2) and min(len(word), len(token)) >= 4:
            matcher = SequenceMatcher(None, token, word)
            if matcher.quick_ratio() > max(best, FUZZY_TOKEN - 0.01):
                best = max(best, matcher.ratio())
    return best


def _score(query: list[str], short: list[str], full: list[str]) -> float:
    if query == short or "".join(query) == "".join(short) or query == full:
        return 1.0
    if set(query) <= set(short):
        return 0.93 if query[-1] == short[-1] else 0.90
    if set(query) <= set(full):
        return 0.80
    words = short + full
    similarities = [_token_similarity(t, words) for t in query]
    if min(similarities) < FUZZY_TOKEN:
        return 0.0
    return 0.75 * sum(similarities) / len(similarities)


def search_players(name: str, limit: int = 6) -> list[tuple[float, PlayerRef]]:
    index = _players()
    query = normalize(PLAYER_NICKNAMES.get(normalize(name), name)).split()
    if not query:
        return []
    scored = [
        (score, ref) for ref, short, full in zip(index.refs, index.short, index.full, strict=True)
        if (score := _score(query, short, full)) > 0
    ]
    scored.sort(key=lambda item: (-round(item[0], 3), -item[1].prominence))
    return scored[:limit]


def resolve_player(name: str, team: str | None = None) -> Resolution[PlayerRef]:
    """``name`` may also be a season id, which the other tools return."""
    if name.strip().isdigit():
        ref = player_by_id(int(name))
        return Resolution(ref, [ref] if ref else [])
    scored = search_players(name, limit=40)
    if team and (club := resolve_team(team).match):
        scored = [item for item in scored if item[1].team_id == club.id] or scored
    if not scored:
        return Resolution()
    top = scored[0][0]
    close = sorted((ref for score, ref in scored if score >= top - 0.05), key=lambda r: -r.prominence)
    if len(close) == 1 or close[0].prominence >= CLEARLY_MORE_PROMINENT * close[1].prominence:
        return Resolution(close[0], close[:6], assumed=len(close) > 1)
    return Resolution(None, close[:6])


def player_by_id(season_stats_id: int) -> PlayerRef | None:
    index = _players()
    for ref in index.refs:
        if ref.id == season_stats_id:
            return ref
    frame = store.season_stats()  # the shorter of two league seasons
    if len(frame) == 0 or season_stats_id not in frame.index:
        return None
    row = frame.loc[season_stats_id]
    return PlayerRef(season_stats_id, int(row["player_id"]), row["name"], row["full_name"].replace("''", "'"),
                     row["team"], int(row["team_id"]), row["competition"], float(row["minutes"]) / 90)


# ----------------------------------------------------------------------------------- teams -------
def resolve_team(name: str) -> Resolution[TeamInfo]:
    teams = store.teams()
    if name.strip().isdigit():
        team = teams.get(int(name))
        return Resolution(team, [team] if team else [])
    index = _teams()
    key = normalize(name)
    core = " ".join(w for w in key.split() if w not in _CLUB_WORDS)
    for phrase in (key, core):
        if phrase in index.phrases:
            found = [teams[i] for i in index.phrases[phrase]]
            return Resolution(found[0] if len(found) == 1 else None, found)
    if not key:
        return Resolution()
    # Part of a name ("Manchester"), then misspellings.
    partial = [t for t in teams.values() if set(key.split()) <= set(normalize(t.name).split())]
    if partial:
        return Resolution(partial[0] if len(partial) == 1 else None, sorted(partial, key=lambda t: t.name))
    # A longer official form of a known name.
    longer = [t for t in teams.values() if (words := set(normalize(t.name).split()) - _CLUB_WORDS) and words <= set(key.split())]
    if longer:
        return Resolution(longer[0] if len(longer) == 1 else None, longer)
    scored = sorted(
        ((SequenceMatcher(None, key, phrase).ratio(), ids[0]) for phrase, ids in index.phrases.items()), reverse=True
    )
    best = [(score, team_id) for score, team_id in scored if score >= FUZZY_TOKEN]
    if not best:
        return Resolution()
    found = [teams[i] for i in dict.fromkeys(team_id for _, team_id in best)]
    clear = len(found) == 1 or best[0][0] - next(s for s, i in best if i != best[0][1]) > 0.05
    return Resolution(found[0] if clear else None, found[:5])


# ---------------------------------------------------------------------------- free text ----------
@dataclass
class Mention:
    kind: str  # "player" | "team"
    text: str
    start: int
    player: Resolution[PlayerRef] | None = None
    team: Resolution[TeamInfo] | None = None


@dataclass
class Mentions:
    items: list[Mention] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)  # capitalised names that match nothing

    @property
    def players(self) -> list[Mention]:
        return [m for m in self.items if m.kind == "player"]

    @property
    def teams(self) -> list[Mention]:
        return [m for m in self.items if m.kind == "team"]


_WORD = re.compile(r"[^\W_]+(?:['’`-][^\W_]+)*")
_POSSESSIVE = re.compile(r"(?<=\w)['’`´]s\b")


def find_mentions(text: str, *, fuzzy: bool = True) -> Mentions:
    """Scan a question for player and club names, longest names first."""
    text = _POSSESSIVE.sub("  ", text)  # "Real Madrid's"; the same length, so positions stay valid
    words = [(m.group(), m.start()) for m in _WORD.finditer(text)]
    # "man-of-the-match" and "Saint-Germain" both need their parts.
    parts = [(p, s) for w, s in words for p in re.split(r"-", w) if p]
    keys = [normalize(p) for p, _ in parts]
    first_of_sentence = {i for i, (_, s) in enumerate(parts) if i == 0 or re.search(r"[.?!:]\s*$", text[:s])}
    capital = [p[0].isupper() for p, _ in parts]
    player_index, team_index = _players(), _teams()
    used = [False] * len(parts)
    result = Mentions()

    def is_name(start: int, size: int) -> bool:
        """A single ordinary word is a name only if capitalised inside a sentence."""
        if size > 1:
            return any(keys[i] not in COMMON_WORDS for i in range(start, start + size))
        if keys[start] in COMMON_WORDS:
            return capital[start] and start not in first_of_sentence
        return True

    for size in range(max(player_index.longest, team_index.longest), 0, -1):
        for start in range(len(parts) - size + 1):
            span = range(start, start + size)
            phrase = " ".join(keys[start:start + size])
            if any(used[i] for i in span) or phrase in COMPETITION_ALIASES or not is_name(start, size):
                continue
            surface = " ".join(p for p, _ in parts[start:start + size])
            if phrase in team_index.phrases and not (phrase in _WORD_TEAMS and not capital[start]):
                mention = Mention("team", surface, start, team=resolve_team(phrase))
            elif phrase in player_index.phrases:
                mention = Mention("player", surface, start, player=resolve_player(phrase))
            else:
                continue
            result.items.append(mention)
            for i in span:
                used[i] = True
    if fuzzy:
        _add_misspelt(result, parts, keys, capital, first_of_sentence, used)
    result.items.sort(key=lambda m: m.start)
    return result


def _add_misspelt(result: Mentions, parts: list[tuple[str, int]], keys: list[str], capital: list[bool],
                  first_of_sentence: set[int], used: list[bool]) -> None:
    """Runs of capitalised words that are not known names: correct the spelling or report them as unknown."""
    competition_words = {w for alias in COMPETITION_ALIASES for w in alias.split()}
    i = 0
    while i < len(parts):
        if used[i] or not capital[i] or keys[i] in COMMON_WORDS or keys[i] in competition_words or len(keys[i]) < 3:
            i += 1
            continue
        j = i
        while j < len(parts) and not used[j] and capital[j] and keys[j] not in COMMON_WORDS:
            j += 1
        surface = " ".join(p for p, _ in parts[i:j])
        player, team = resolve_player(surface), resolve_team(surface)
        if team.match and not player.match:
            result.items.append(Mention("team", surface, i, team=team))
        elif player.candidates:
            result.items.append(Mention("player", surface, i, player=player))
        elif i not in first_of_sentence and keys[i] not in _MONTHS and not surface.isupper():
            result.unknown.append(surface)
        for k in range(i, j):
            used[k] = True
        i = j


def find_competition(text: str) -> store.CompetitionInfo | None:
    key = f" {normalize(_POSSESSIVE.sub(" ", text))} "
    by_code = {c.code: c for c in store.competitions().values()}
    for alias in sorted(COMPETITION_ALIASES, key=len, reverse=True):
        if f" {alias} " in key and COMPETITION_ALIASES[alias] in by_code:
            return by_code[COMPETITION_ALIASES[alias]]
    return None


# -------------------------------------------------------------------- seasons, dates, scores -----
_MONTHS = {name: i for i, names in enumerate((
    ("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"),
    ("july", "jul"), ("august", "aug"), ("september", "sep", "sept"), ("october", "oct"), ("november", "nov"),
    ("december", "dec")), start=1) for name in names}
_SEASON = re.compile(r"\b((?:19|20)\d{2})\s*[/–-]\s*((?:19|20)?\d{2})\b(?!\s*[/–-]\s*\d)")
_SCORE = re.compile(r"(?<![\d/–-])(\d{1,2})\s*[-–:]\s*(\d{1,2})(?![\d/–-])")


def find_season(text: str) -> str | None:
    """"2015/16", "2015-2016", "this season", "last season" -> "2015/2016"."""
    for found in _SEASON.finditer(text):
        start, end = int(found[1]), int(found[2][-2:])
        if (start + 1) % 100 == end:
            return f"{start}/{start + 1}"
    known, key = store.seasons(), normalize(text)
    if not known:
        return None
    if re.search(r"\b(this|current|ongoing|present) (season|year|campaign)\b|\bright now\b|\bcurrently\b", key):
        return known[-1]
    if re.search(r"\b(last|previous|past) (season|year|campaign)\b", key) and len(known) > 1:
        return known[-2]
    if found := re.search(r"\b((?:19|20)\d{2}) season\b|\bseason ((?:19|20)\d{2})\b", key):
        year = int(found[1] or found[2])
        return f"{year}/{year + 1}"
    return None


def find_dates(text: str) -> tuple[dt.date, dt.date] | None:
    """A day, month or calendar year mentioned in the text, as an inclusive range."""
    if found := re.search(r"\b((?:19|20)\d{2})-(\d{2})-(\d{2})\b", text):
        return _day(int(found[1]), int(found[2]), int(found[3]))
    text = _SEASON.sub(" ", text)
    key = normalize(text)
    names = "|".join(_MONTHS)
    if found := re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({names}) ((?:19|20)\d{{2}})\b", key):
        return _day(int(found[3]), _MONTHS[found[2]], int(found[1]))
    if found := re.search(rf"\b({names}) (\d{{1,2}})(?:st|nd|rd|th)? ((?:19|20)\d{{2}})\b", key):
        return _day(int(found[3]), _MONTHS[found[1]], int(found[2]))
    if found := re.search(rf"\b({names}) ((?:19|20)\d{{2}})\b", key):
        first = dt.date(int(found[2]), _MONTHS[found[1]], 1)
        return first, (first + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    if (found := re.search(r"\b((?:19|20)\d{2})\b", key)) and not re.search(r"season", key):
        return dt.date(int(found[1]), 1, 1), dt.date(int(found[1]), 12, 31)
    return None


def _day(year: int, month: int, day: int) -> tuple[dt.date, dt.date] | None:
    try:
        date = dt.date(year, month, day)
    except ValueError:
        return None
    return date, date


def find_score(text: str) -> tuple[int, int] | None:
    found = _SCORE.search(strip_accents(text))
    if found and int(found[1]) <= 15 and int(found[2]) <= 15:
        return int(found[1]), int(found[2])
    return None


def describe_player(ref: PlayerRef) -> str:
    return f"{ref.name} ({ref.team})"


def describe_season(season: str) -> str:
    return short_season(season)
