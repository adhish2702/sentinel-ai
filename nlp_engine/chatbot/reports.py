"""Written reports about one player or one match.

The figures and the structure are fixed by code. A language model may improve the wording; its text is
kept only if every figure, citation and heading survived unchanged.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from nlp_engine.chatbot import writer
from nlp_engine.providers import Provider, ProviderError, get_provider, report_failure, report_success
from nlp_engine.rag.grounding import SourceBook, cited, figures
from nlp_engine.rag.prompts import REPORT
from nlp_engine.text import join_words, number, ordinal, plural
from nlp_engine.tools import store
from nlp_engine.tools.base import ToolResult
from nlp_engine.tools.matches import match_facts, match_name
from nlp_engine.tools.players import GROUP_NAMES, metric_rows, player_season, similar_players
from nlp_engine.tools.teams import day, head_to_head
from shared.registry import ModelNotTrained

log = logging.getLogger("sentinel.nlp.reports")

OUTFIELD_METRICS = ["np_goals_p90", "npxg_p90", "xa_p90", "key_passes_p90", "progressive_passes_p90",
                    "progressive_carries_p90", "tackles_won_p90", "interceptions_p90", "pressures_p90"]
KEEPER_METRICS = ["save_pct", "goals_prevented_p90", "goals_conceded_p90", "saves_p90", "pass_accuracy_pct",
                  "long_ball_accuracy_pct"]


def scouting_report(season_stats_id: int, *, provider: Provider | None = None) -> dict[str, Any]:
    """``api.ScoutingReport`` for a player season. Raises ``LookupError`` for an unknown id."""
    result = player_season(str(season_stats_id))
    if not result.ok:
        raise LookupError(f"No player season with id {season_stats_id}")
    book, s = SourceBook(), result.facts["summary"]
    draft = scouting_text(season_stats_id, book)
    return _finish(f"Scouting report: {s['player']}, {s['team']} {s['season']}", draft, book, provider)


def match_summary(match_id: int, *, provider: Provider | None = None) -> dict[str, Any]:
    """``api.ScoutingReport`` for a match. Raises ``LookupError`` for an unknown id."""
    results = match_facts(match_id, best=6)
    if not results[0].ok:
        raise LookupError(f"No match with id {match_id}")
    book, match = SourceBook(), results[0].facts["match"]
    draft = match_text(results, book)
    return _finish(f"Match report: {match_name(match)}, {day(match.date)}", draft, book, provider)


# ------------------------------------------------------------------------------------ drafts -----
def scouting_text(season_stats_id: int, book: SourceBook) -> str:
    result = player_season(str(season_stats_id))
    marker = book.add(result)
    s, strong, weak = result.facts["summary"], result.facts["strengths"], result.facts["weaknesses"]
    group, m = GROUP_NAMES[s["position_group"]], writer.mark(marker)
    parts = ["## Summary", writer.season_line(result, marker)]
    enough = s["minutes"] >= store.MIN_MINUTES
    if not enough:
        parts.append(f"He played fewer than {store.MIN_MINUTES} minutes{m}, too few for percentiles, a performance score or "
                     "a comparison with other players. This report is limited to his totals.")
    if s["performance_score"] is not None:
        parts.append(f"His performance score is {number(s['performance_score'], 1)} out of 100, measured against {group}"
                     f"{m}.{_score_parts(season_stats_id, book)}")
    rows = metric_rows(season_stats_id, KEEPER_METRICS if s["position_group"] == "GK" else OUTFIELD_METRICS)
    if rows:
        table = ["| Metric | Value | Percentile |", "| --- | ---: | ---: |"]
        for r in rows:
            value = f"{number(r['value'])}{'%' if r['unit'] == '%' else ' per 90'}"
            table.append(f"| {r['metric']} | {value} | {ordinal(r['percentile']) if r['percentile'] is not None else '-'} |")
        detail = book.add(ToolResult(
            title=f"{s['player']}, key metrics, {s['season']}",
            detail=f"Metrics of {s['player']} with percentiles among {group}; 100 is best.",
            rows=[{k: r[k] for k in ("metric", "value", "unit", "percentile")} for r in rows], link=result.link))
        parts += ["## Output", f"Figures for {s['season']}{writer.mark(detail)}.", "\n".join(table)]
    if enough:
        parts += ["## Strengths", "\n".join(f"- {writer.metric_line(x)}{m}" for x in strong[:6])
                  or "No metric ranks in the top quarter of his position group."]
        parts += ["## Weaknesses", "\n".join(f"- {writer.metric_line(x)}{m}" for x in weak[:5])
                  or "No metric ranks near the bottom of his position group."]
        if role := _role(s, m):
            parts += ["## Role and style", role]
        comparable = similar_players(str(season_stats_id), limit=4)
        if comparable.ok and comparable.rows:
            c = writer.mark(book.add(comparable))
            parts += ["## Comparable players", "\n".join(
                f"- {r['player']} ({r['team']}), similarity {number(r['similarity'])}{c}" for r in comparable.rows)]
    parts += ["## How to read this", "This report uses event data from one league season only. It does not adjust for the strength "
              "of team-mates or opponents, and it says nothing about age, injuries, contract, price or character, because the data "
              "does not contain them. Video and live scouting should confirm it."]
    if result.notes and enough:  # below the threshold the summary already says it
        parts.append(writer.notes(result))
    return "\n\n".join(parts)


def _role(s: dict[str, Any], m: str) -> str:
    out = []
    if s["playing_style"]:
        out.append(f"His statistics fit the playing style \"{s['playing_style']}\"{m}.")
    if s["position_group"] != "GK" and max(s["goals"], s["xg"]) >= 5:
        gap = s["goals"] - s["xg"]
        relation = ("about as many as his chances were worth" if abs(gap) < 2 else
                    "more than his chances were worth, which is hard to repeat" if gap > 0 else
                    "fewer than his chances were worth, through finishing, goalkeeping or luck")
        out.append(f"He scored {plural(s['goals'], 'goal')} from {number(s['xg'])} expected goals, {relation}{m}.")
    return " ".join(out)


def _score_parts(season_stats_id: int, book: SourceBook) -> str:
    """Which parts of his game carry the performance score."""
    from recommendation_engine import explain_score

    try:
        components = explain_score(season_stats_id)["components"]
    except (ModelNotTrained, LookupError) as exc:  # the score itself is stored; only its breakdown is missing
        log.warning("No score breakdown for player season %s: %s", season_stats_id, exc)
        return ""
    if len(components) < 2:
        return ""
    marker = book.add(ToolResult(
        title="Components of the performance score",
        detail="Weighted parts of the score, each from 0 to 100 within the position group.",
        rows=[{"component": c["label"], "score": c["score"], "weight_pct": round(100 * c["weight"])} for c in components],
        link=f"/players/{season_stats_id}"))
    high, low = max(components, key=lambda c: c["score"]), min(components, key=lambda c: c["score"])
    return (f" His best component is {high['label'].lower()} ({number(high['score'], 1)}), his lowest is "
            f"{low['label'].lower()} ({number(low['score'], 1)}){writer.mark(marker)}.")


def match_text(results: list[ToolResult], book: SourceBook) -> str:
    """``results`` as returned by ``match_facts``: the match, then the ranking of players if there is event data."""
    result, *ranking = results
    marker = book.add(result)
    f = result.facts
    home, away, m = f["home"].name, f["away"].name, writer.mark(marker)
    parts = ["## Result", writer.match_intro(result, marker)]
    if not f["has_events"]:
        parts.append("Only the result is known, so this report cannot say how the match was played or who played well.")
    if story := writer.match_story(result, marker):
        parts += ["## How it went", story]
    if f["stats"]:
        table = [f"| Measure | {home} | {away} |", "| --- | ---: | ---: |"]
        table += [f"| {label} | {_cell(x)} | {_cell(y)} |" for label, (x, y) in f["stats"].items()]
        parts += ["## Key numbers", f"Team statistics of the match{m}.", "\n".join(table)]
    if ranking and ranking[0].facts["players"]:
        parts += ["## Best performers", writer.best_players(ranking[0], book.add(ranking[0])),
                  "Ratings come from a fixed formula over event data, so they miss positioning and work away from the ball."]
    meetings = head_to_head(str(f["home"].id), str(f["away"].id))
    if meetings.ok and meetings.facts["total"] > 1:
        h, r = meetings.facts, meetings.facts["record"]
        parts += ["## Context", f"In {h['total']} league meetings in the data, {home} won {r['won']}, {away} won {r['lost']} and "
                  f"{r['drawn']} {'was' if r['drawn'] == 1 else 'were'} drawn{writer.mark(book.add(meetings))}."]
    if result.notes:
        parts.append(writer.notes(result))
    return "\n\n".join(parts)


def _cell(value: Any) -> str:
    return value if isinstance(value, str) else number(value)


# ------------------------------------------------------------------------------------ wording ----
def _finish(title: str, draft: str, book: SourceBook, provider: Provider | None) -> dict[str, Any]:
    provider = provider or get_provider()
    content, written_by, fallback = draft, provider.name, provider.is_fallback
    failure = getattr(provider, "failure", None)
    if not provider.is_fallback:
        try:
            edited = _rewrite(provider, draft)
        except Exception as exc:  # the draft is complete without the model, whatever its client raises
            if not isinstance(exc, ProviderError):
                log.exception("Unexpected failure while %s edited a report", provider.name)
            failure = str(exc) if isinstance(exc, ProviderError) else "It failed unexpectedly."
            report_failure(provider, failure)
            written_by, fallback = "grounded_fallback", True
        else:
            report_success()
            if problem := changed(draft, edited):
                log.warning("Report edit discarded: %s", problem)
                written_by, fallback = "grounded_fallback", True
                content = f"{draft}\n\n_The language model's edit was discarded because it {problem}. This is the original draft._"
            else:
                content = edited
    if failure:
        content = f"{content}\n\n_{unavailable(failure)}_"
    return {
        "title": title, "content": content, "sources": book.refs(cited(content)), "provider": written_by,
        "is_fallback": fallback, "generated_at": dt.datetime.now(dt.UTC),
    }


def unavailable(reason: str) -> str:
    """Said in every text that was meant for a language model but had to be composed without one."""
    return f"The language model is unavailable: {reason} This text was composed directly from the database."


def _rewrite(provider: Provider, draft: str) -> str:
    step = provider.start(REPORT, [{"role": "user", "content": f"<draft>\n{draft}\n</draft>"}], []).step(allow_tools=False)
    if not step.text or step.truncated:
        raise ProviderError("The language model returned an incomplete text.")
    text = step.text.strip()
    for fence in ("```markdown", "```md", "```"):
        if text.startswith(fence) and text.endswith("```"):
            text = text[len(fence):-3].strip()
            break
    return text.removeprefix("<draft>").removesuffix("</draft>").strip()


def changed(draft: str, edited: str) -> str | None:
    """Why an edited report cannot be trusted, or None."""
    def values(text: str) -> list[Counter[tuple[float, int]]]:
        # Counted section by section: a plain set would accept 3-0 for 2-0 as soon as a 3 stands anywhere else.
        return [Counter((f.value, f.decimals) for f in figures(part)) for part in re.split(r"(?m)^#+ .*$", text)]

    def headings(text: str) -> list[str]:
        return [line.strip() for line in text.splitlines() if line.startswith("#")]

    checks: list[tuple[str, Callable[[str], Any]]] = [
        ("changed figures", values), ("changed citations", lambda t: set(cited(t))), ("changed the headings", headings)]
    return join_words([problem for problem, extract in checks if extract(draft) != extract(edited)]) or None


__all__ = ["match_summary", "match_text", "scouting_report", "scouting_text", "unavailable"]
