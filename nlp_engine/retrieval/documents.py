"""Every indexed passage is generated from the database, the model registry or the reviewed knowledge file.

Passages repeat only what the structured tools would return, so a retrieved text can never contradict
a query. Links point to pages of the application.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select

from nlp_engine.text import join_words, ordinal, plural, short_season, the_league
from nlp_engine.tools import matches as match_tools
from nlp_engine.tools import players as player_tools
from nlp_engine.tools import store
from nlp_engine.tools import teams as team_tools
from shared.config import REPO_ROOT
from shared.db import session_scope
from shared.db.models import STAT_COLUMNS, Match, ModelVersion, Player, PlayerMatchStats, Shot

log = logging.getLogger("sentinel.nlp.documents")

KNOWLEDGE_FILE = Path(__file__).with_name("knowledge.md")
MODEL_DOCS = REPO_ROOT / "docs" / "MODEL_DOCUMENTATION.md"
GROUP_SINGULAR = {"GK": "goalkeeper", "DF": "defender", "MF": "midfielder", "FW": "forward"}


@dataclass(frozen=True)
class Document:
    id: str  # stable key, e.g. "player:1109" or "glossary:xg"
    kind: str  # player | team | match | glossary | method
    title: str
    text: str
    link: str | None = None
    aliases: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        object.__setattr__(self, "aliases", tuple(self.aliases))  # JSON gives a list back


def build_documents() -> list[Document]:
    return [*knowledge_documents(), *metric_documents(), *model_documents(), coverage_document(),
            *team_documents(), *player_documents(), *match_documents()]


# ------------------------------------------------------------------------ definitions, methods ---
_HEADING = re.compile(r"^## (?P<id>\S+) \| (?P<title>[^|\n]+?)(?: \| (?P<aliases>[^\n]*))?\n", re.MULTILINE)


def knowledge_documents(path: Path = KNOWLEDGE_FILE) -> list[Document]:
    """``## kind:slug | Title | alias; alias`` followed by the passage."""
    text = path.read_text(encoding="utf-8")
    heads = list(_HEADING.finditer(text))
    out = []
    for head, following in zip(heads, [*heads[1:], None], strict=True):
        body = text[head.end():following.start() if following else len(text)].strip()
        aliases = tuple(a.strip() for a in (head["aliases"] or "").split(";") if a.strip())
        out.append(Document(head["id"], head["id"].split(":")[0], head["title"], " ".join(body.split()),
                            "/explainability", aliases))
    if MODEL_DOCS.exists() and path == KNOWLEDGE_FILE:
        out += _sections(MODEL_DOCS)
    return out


def _sections(path: Path, limit: int = 1400) -> list[Document]:
    """One passage per heading of a project document, without code blocks and tables."""
    text = re.sub(r"```.*?```", " ", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    out = []
    for i, part in enumerate(re.split(r"^#{1,3} ", text, flags=re.MULTILINE)[1:]):
        title, _, body = part.partition("\n")
        body = " ".join(line.strip() for line in body.splitlines() if line.strip() and not line.startswith("|"))
        if len(body) > 80:
            out.append(Document(f"method:doc-{i}", "method", title.strip(), body[:limit], "/explainability"))
    return out


def metric_documents() -> list[Document]:
    from ml_engine.metrics_catalogue import METRICS

    out = []
    for m in METRICS:
        better = "Higher is better." if m.higher_is_better else "Lower is better."
        text = f"{m.description} {'' if 'Lower is better' in m.description else better} Metric group: {m.group}."
        out.append(Document(f"glossary:metric-{m.key}", "glossary", f"{m.label} (player metric)", " ".join(text.split()),
                            "/explainability", (m.label,)))
    return out


def model_documents() -> list[Document]:
    """One passage per active model with its measured results, so that quality claims follow the registry."""
    with session_scope() as session:
        versions = list(session.scalars(select(ModelVersion).where(ModelVersion.is_active).order_by(ModelVersion.name)))
    out = []
    for v in versions:
        scores = [f"{k.replace('_', ' ')} {float(x):.3f}" for k, x in (v.metrics or {}).items()
                  if isinstance(x, int | float) and not isinstance(x, bool)][:8]
        name = v.name.replace("_", " ")
        out.append(Document(
            f"method:model-{v.name}", "method", f"Active {name} model",
            f"The active {name} model uses {v.algorithm.replace('_', ' ')} (version {v.version}, trained "
            f"{team_tools.day(v.trained_at.date())}). Test results: {', '.join(scores) or 'not recorded'}.",
            "/explainability"))
    return out


def coverage_document() -> Document:
    coverage = team_tools.data_coverage()
    leagues = "; ".join(
        f"{r['league']} from {r['first_season']} to {r['last_season']} ({r['matches']:,} matches)" for r in coverage.rows)
    return Document(
        "method:coverage", "method", "Data coverage: leagues and seasons",
        f"{coverage.detail} Results: {leagues}. {' '.join(coverage.notes)} Shots, cards, corners and xG exist only for "
        "matches with event data.", "/explainability",
        ("data coverage", "which seasons", "which leagues", "what data", "how recent is the data"))


# -------------------------------------------------------------------------------------- teams ----
def team_documents() -> list[Document]:
    out, frame = [], store.season_stats()
    with session_scope() as session:
        xg = pd.DataFrame(session.execute(select(
            Match.season, Match.home_team_id, Match.away_team_id, Match.home_xg, Match.away_xg,
        ).where(Match.home_xg.is_not(None))).mappings().all())
    for league in store.league_seasons():
        table = team_tools.league_table(league.competition_id, league.season)
        finished, caveat = team_tools.season_state(league.competition_id, league.season, len(table))
        season = short_season(league.season)
        for r in table:
            place = f"{'finished' if finished else 'are'} {ordinal(r['position'])} of {len(table)}"
            text = (f"{r['team']} {place} in {the_league(league.competition)} {season} with {r['points']} points from "
                    f"{r['played']} matches: {r['won']} wins, {r['drawn']} draws, {r['lost']} defeats, "
                    f"{r['goals_for']} goals scored and {r['goals_against']} conceded.")
            if finished and not caveat and r["position"] == 1:
                text += " They won the league title."
            if caveat:
                text += f" {caveat}"
            if league.event_matches:
                home, away = xg[(xg.season == league.season) & (xg.home_team_id == r["team_id"])], \
                    xg[(xg.season == league.season) & (xg.away_team_id == r["team_id"])]
                text += (f" Expected goals: {home.home_xg.sum() + away.away_xg.sum():.1f} for and "
                         f"{home.away_xg.sum() + away.home_xg.sum():.1f} against.")
                squad = frame[(frame["team_id"] == r["team_id"]) & (frame["season"] == league.season)]
                best = squad.sort_values(["goals", "assists"], ascending=False).head(3)
                text += " Leading scorers: " + join_words([f"{p['name']} ({p['goals']})" for _, p in best.iterrows()]) + "."
            out.append(Document(f"team:{r['team_id']}:{league.season}", "team",
                                f"{r['team']}, {league.competition} {season}", text, f"/teams/{r['team_id']}"))
    return out


# ------------------------------------------------------------------------------------ players ----
def player_documents() -> list[Document]:
    out = []
    for season_id, row in store.season_stats().iterrows():
        s = player_tools.season_summary(int(season_id))
        full = row["full_name"].replace("''", "'")
        name = s["player"] if full == s["player"] else f"{s['player']} ({full})"
        text = (f"{name} is a {GROUP_SINGULAR[s['position_group']]} from {s['country'] or 'an unrecorded country'} who played "
                f"{s['position'].lower()} for {s['team']} in {the_league(s['league'])} {s['season']}: "
                f"{plural(s['matches'], 'match', 'matches')}, {s['minutes']:,} minutes, {plural(s['goals'], 'goal')} "
                f"({s['xg']:.1f} xG) and {plural(s['assists'], 'assist')} ({s['xa']:.1f} xA).")
        metrics = [m for m in player_tools.metric_rows(int(season_id), player_tools.PROFILE_METRICS[s["position_group"]])
                   if m["percentile"] is not None]
        strong = sorted((m for m in metrics if m["percentile"] >= player_tools.STRONG_PERCENTILE), key=lambda m: -m["percentile"])
        weak = sorted((m for m in metrics if m["percentile"] <= player_tools.WEAK_PERCENTILE), key=lambda m: m["percentile"])
        if strong:
            text += f" Strengths: {', '.join(player_tools.percentile_phrase(m) for m in strong[:5])}."
        if weak:
            text += f" Weaknesses: {', '.join(player_tools.percentile_phrase(m) for m in weak[:3])}."
        if s["playing_style"]:
            text += f" Playing style: {s['playing_style']}."
        if s["performance_score"] is not None:
            text += f" Performance score {s['performance_score']} out of 100."
        if not metrics:
            text += " Too few minutes for percentiles."
        out.append(Document(f"player:{season_id}", "player", f"{s['player']}, {s['team']} {s['season']}", text,
                            f"/players/{season_id}"))
    return out


# ------------------------------------------------------------------------------------ matches ----
def match_documents() -> list[Document]:
    from ml_engine.prediction.rating import match_ratings

    names, leagues = store.teams(), store.competitions()
    stats = PlayerMatchStats
    with session_scope() as session:
        fixtures = list(session.scalars(select(Match).where(Match.statsbomb_id.is_not(None)).order_by(Match.date, Match.id)))
        goals = session.execute(
            select(Shot.match_id, Shot.team_id, Shot.minute, Shot.shot_type, Player.short_name)
            .join(Player, Player.id == Shot.player_id).where(Shot.is_goal, Shot.period <= 4)
            .order_by(Shot.period, Shot.minute, Shot.second)).all()
        frame = pd.DataFrame(session.execute(
            select(stats.player_id, stats.match_id, stats.team_id, stats.position, stats.started, stats.minutes,
                   *(getattr(stats, c) for c in STAT_COLUMNS), Player.short_name.label("name"), Player.position_group)
            .join(Player, Player.id == stats.player_id)).mappings().all())
    if frame.empty:
        return []
    scored: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for g in goals:
        scored[g.match_id].append({"team_id": g.team_id, "minute": g.minute + 1, "scorer": g.short_name,
                                   "penalty": g.shot_type == "Penalty"})
    frame["rating"] = match_ratings(frame)
    best = frame.sort_values("rating", ascending=False).groupby("match_id").head(3)
    top = {match_id: rows.to_dict("records") for match_id, rows in best.groupby("match_id")}
    out = []
    for m in fixtures:
        home, away = names[m.home_team_id].name, names[m.away_team_id].name
        if m.home_goals == m.away_goals:
            outcome = f"{home} and {away} drew {m.home_goals}-{m.away_goals}"
        else:
            won_home = m.home_goals > m.away_goals
            winner, loser = (home, away) if won_home else (away, home)
            outcome = (f"{winner} beat {loser} {max(m.home_goals, m.away_goals)}-{min(m.home_goals, m.away_goals)} "
                       f"{'at home' if won_home else 'away'}")
        text = (f"{outcome} in {the_league(leagues[m.competition_id].name)} {short_season(m.season)} on "
                f"{team_tools.day(m.date)}.")
        for team_id, team in ((m.home_team_id, home), (m.away_team_id, away)):
            if phrase := match_tools.scorers_phrase(scored[m.id], team_id):
                text += f" {team} goals: {phrase}."
        text += (f" Expected goals {home} {m.home_xg:.2f}, {away} {m.away_xg:.2f}. Shots {m.home_shots}-{m.away_shots}, "
                 f"possession {m.home_possession:.0f}%-{m.away_possession:.0f}%.")
        praised = [f"{p['name']} ({p['rating']:.1f}{': ' + why if (why := match_tools.reasons(p)) else ''})"
                   for p in top.get(m.id, [])]
        text += f" Best rated players: {'; '.join(praised)}."
        out.append(Document(f"match:{m.id}", "match", f"{match_tools.match_name(m)}, {team_tools.day(m.date)}", text,
                            f"/matches/{m.id}"))
    return out
