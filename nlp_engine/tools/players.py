"""Player questions: season statistics, comparisons, rankings, similarity. Event data covers one season."""

from __future__ import annotations

import math
from typing import Any

from nlp_engine.text import join_words, number, ordinal, short_season, the_league
from nlp_engine.tools import store
from nlp_engine.tools.base import ToolResult, failure
from nlp_engine.tools.entities import (
    PlayerRef,
    Resolution,
    describe_player,
    find_competition,
    resolve_player,
    resolve_team,
)
from shared.registry import ModelNotTrained

GROUP_NAMES = {"GK": "goalkeepers", "DF": "defenders", "MF": "midfielders", "FW": "forwards"}
TOTALS = {  # season totals that can be ranked, besides the per-90 catalogue
    "goals": "Goals", "assists": "Assists", "xg": "Expected goals (xG)", "xa": "Expected assists (xA)",
    "np_goals": "Non-penalty goals", "shots": "Shots", "key_passes": "Key passes", "passes_completed": "Passes completed",
    "progressive_passes": "Progressive passes", "dribbles_completed": "Successful dribbles",
    "tackles_won": "Tackles won", "interceptions": "Interceptions", "saves": "Saves", "minutes": "Minutes",
    "yellow_cards": "Yellow cards", "red_cards": "Red cards", "performance_score": "Performance score",
}
# The catalogue metrics worth quoting for each position group, in reading order.
PROFILE_METRICS = {
    "GK": ["save_pct", "goals_prevented_p90", "goals_conceded_p90", "saves_p90", "pass_accuracy_pct",
           "long_ball_accuracy_pct"],
    "DF": ["tackles_won_p90", "interceptions_p90", "clearances_p90", "aerial_win_pct", "blocks_p90",
           "progressive_passes_p90", "pass_accuracy_pct", "progressive_carries_p90", "crosses_p90", "xa_p90",
           "turnovers_p90", "fouls_committed_p90"],
    "MF": ["progressive_passes_p90", "key_passes_p90", "xa_p90", "passes_into_box_p90", "pass_accuracy_pct",
           "dribbles_completed_p90", "progressive_carries_p90", "tackles_won_p90", "interceptions_p90",
           "pressures_p90", "ball_recoveries_p90", "npxg_p90", "turnovers_p90", "aerial_win_pct"],
    "FW": ["np_goals_p90", "npxg_p90", "shots_p90", "xg_per_shot_pct", "shot_accuracy_pct", "touches_in_box_p90",
           "xa_p90", "key_passes_p90", "dribbles_completed_p90", "progressive_carries_p90", "pressures_p90",
           "aerial_win_pct", "turnovers_p90"],
}
# totals whose rate in the catalogue has another name
RATE_OF_TOTAL = {"goals": "np_goals_p90", "xg": "npxg_p90", "passes_completed": "passes_p90"}
STRONG_PERCENTILE, WEAK_PERCENTILE = 75, 30


def coverage_note() -> str:
    """Which seasons player questions can be answered for, read from the data."""
    covered = [short_season(s) for s in store.event_seasons()]
    leagues = list(dict.fromkeys(s.competition for s in store.league_seasons() if s.event_matches))
    if not covered:
        return "No player data is loaded."
    return f"Player data covers only {join_words(covered)} in {join_words([the_league(name) for name in leagues])}."


def unresolved(name: str, found: Resolution[PlayerRef]) -> ToolResult:
    if found.candidates:
        return failure("ambiguous", f"Several players match '{name}'",
                       f"'{name}' could be {join_words([describe_player(c) for c in found.candidates[:5]], 'or')}.",
                       [describe_player(c) for c in found.candidates[:5]])
    return failure("not_found", f"No player called '{name}'",
                   f"There is no player called '{name}' in the event data. {coverage_note()}")


def _assumption(name: str, found: Resolution[PlayerRef]) -> list[str]:
    if not found.assumed or not found.match:
        return []
    others = join_words([describe_player(c) for c in found.candidates if c.id != found.match.id][:3], "or")
    return [f"'{name}' was read as {describe_player(found.match)}, not {others}."]


def _clean(value: Any, digits: int = 2) -> Any:
    """Plain JSON-friendly numbers, rounded for display."""
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return None
    if hasattr(value, "item"):
        return _clean(value.item(), digits)
    return round(value, digits) if isinstance(value, float) else value


def label_in_text(label: str) -> str:
    """"Key passes" -> "key passes", but "Expected goals (xG)" keeps its symbol and "XG" stays upper case."""
    return label if label[:2].isupper() else label[0].lower() + label[1:]


def metric_rows(season_id: int, keys: list[str]) -> list[dict[str, Any]]:
    from ml_engine.metrics_catalogue import METRIC_BY_KEY

    stats, ranks = store.season_stats().loc[season_id], store.percentiles()
    rows = []
    for key in keys:
        value = _clean(float(stats[key]))
        if value is None:
            continue
        metric = METRIC_BY_KEY[key]
        rank = _clean(float(ranks.loc[season_id, key]), 0) if season_id in ranks.index else None
        rows.append({
            "metric": metric.label, "value": value, "unit": "per 90" if metric.unit == "per90" else "%",
            # the best of 400 players rounds to 100, but nobody is better than all of them including himself
            "percentile": min(99, max(1, int(rank))) if rank is not None else None, "group": metric.group,
            "higher_is_better": metric.higher_is_better,
        })
    return rows


def season_summary(season_id: int) -> dict[str, Any]:
    s = store.season_stats().loc[season_id]
    return {
        "player": s["name"], "team": s["team"], "league": s["competition"], "season": short_season(s["season"]),
        "position": s["position"], "position_group": s["position_group"], "country": s["country"],
        "matches": int(s["matches"]), "starts": int(s["starts"]), "minutes": round(float(s["minutes"])),
        "goals": int(s["goals"]), "penalty_goals": int(s["goals"] - s["np_goals"]), "assists": int(s["assists"]),
        "xg": _clean(float(s["xg"])), "xa": _clean(float(s["xa"])),
        "performance_score": _clean(float(s["performance_score"]), 1),
        "playing_style": s["cluster_label"] if isinstance(s["cluster_label"], str) else None,
    }


_SUMMARY_ROWS = (
    ("Matches", "matches"), ("Starts", "starts"), ("Minutes", "minutes"), ("Goals", "goals"),
    ("of which penalties", "penalty_goals"), ("Assists", "assists"), ("Expected goals (xG)", "xg"),
    ("Expected assists (xA)", "xa"), ("Performance score (0-100)", "performance_score"),
    ("Playing style", "playing_style"),
)


def player_season(player: str, team: str | None = None) -> ToolResult:
    """Season totals, per-90 metrics and percentiles of one player."""
    found = resolve_player(player, team)
    if not found.match:
        return unresolved(player, found)
    ref, summary = found.match, season_summary(found.match.id)
    metrics = metric_rows(ref.id, PROFILE_METRICS[summary["position_group"]])
    notes = _assumption(player, found)
    if summary["minutes"] < store.MIN_MINUTES:
        notes.append(f"With {summary['minutes']:,} minutes he is below the {store.MIN_MINUTES}-minute threshold, "
                     "so percentiles and a performance score are not given.")
    frame = store.season_stats()
    for row in frame[(frame["player_id"] == ref.player_id) & (frame.index != ref.id)].itertuples():
        notes.append(f"He also played {round(row.minutes):,} minutes for {row.team} in {row.competition}, "
                     "which are not included.")
    ranked = [m for m in metrics if m["percentile"] is not None]
    strengths = sorted((m for m in ranked if m["percentile"] >= STRONG_PERCENTILE), key=lambda m: -m["percentile"])
    weaknesses = sorted((m for m in ranked if m["percentile"] <= WEAK_PERCENTILE), key=lambda m: m["percentile"])
    rows = [{"metric": label, "value": summary[key]} for label, key in _SUMMARY_ROWS if summary[key] is not None]
    rows += [{"metric": f"{m['metric']} ({m['unit']})", "value": m["value"], "percentile": m["percentile"]}
             for m in metrics]
    return ToolResult(
        title=f"{ref.name}, {summary['team']}, {summary['season']}",
        detail=f"Season statistics of {ref.name} ({summary['position']}) in {the_league(summary['league'])} "
               f"{summary['season']}. Percentiles compare him with {GROUP_NAMES[summary['position_group']]} of the "
               f"covered leagues who played at least {store.MIN_MINUTES} minutes; 100 is best.",
        rows=rows, link=f"/players/{ref.id}", notes=notes,
        facts={"ref": ref, "summary": summary, "metrics": metrics, "strengths": strengths, "weaknesses": weaknesses},
    )


def player_metric(player: str, metric: str) -> ToolResult:
    """One statistic of one player: season total, rate per 90 minutes and percentile, as far as they exist."""
    from ml_engine.metrics_catalogue import METRIC_BY_KEY

    described = metric_label(metric)
    if not described:
        return failure("not_found", f"Unknown metric '{metric}'", f"Available: {', '.join([*TOTALS, *METRIC_BY_KEY])}.")
    found = resolve_player(player)
    if not found.match:
        return unresolved(player, found)
    ref, summary = found.match, season_summary(found.match.id)
    label, base = label_in_text(described[0]), metric.removesuffix("_p90")
    facts: dict[str, Any] = {"ref": ref, "summary": summary, "label": label, "total": None, "rate": None}
    rows = []
    if base in TOTALS:
        facts["total"] = _clean(float(store.season_stats().loc[ref.id, base]), 1 if base == "performance_score" else 2)
        if facts["total"] is not None:
            rows.append({"metric": TOTALS[base], "value": facts["total"]})
    rate = metric if metric in METRIC_BY_KEY else RATE_OF_TOTAL.get(metric, f"{metric}_p90")
    if rate in METRIC_BY_KEY and (values := metric_rows(ref.id, [rate])):
        facts["rate"] = values[0]
        rows.append({"metric": f"{values[0]['metric']} ({values[0]['unit']})", "value": values[0]["value"],
                     "percentile": values[0]["percentile"]})
    if not rows:
        return failure("unavailable", f"No {label} for {ref.name}", f"There is no value for {label} of {ref.name}.")
    rows += [{"metric": name, "value": summary[key]} for name, key in _SUMMARY_ROWS[:3]]
    return ToolResult(
        title=f"{ref.name}, {label}, {summary['season']}",
        detail=f"{described[0]} of {ref.name} ({summary['team']}) in {the_league(summary['league'])} {summary['season']}. "
               f"Percentiles compare him with {GROUP_NAMES[summary['position_group']]} who played at least "
               f"{store.MIN_MINUTES} minutes; 100 is best.",
        rows=rows, link=f"/players/{ref.id}", notes=_assumption(player, found), facts=facts,
    )


def compare_players(players: list[str]) -> ToolResult:
    """Two to four players side by side."""
    if not 2 <= len(players) <= 4:
        return failure("not_found", "Comparison needs two to four players", "Name between two and four players.")
    refs, notes = [], []
    for name in players:
        found = resolve_player(name)
        if not found.match:
            return unresolved(name, found)
        refs.append(found.match)
        notes += _assumption(name, found)
    if len({r.id for r in refs}) < len(refs):
        return failure("not_found", "The same player twice", "Name two different players to compare.")
    summaries = [season_summary(r.id) for r in refs]
    groups = {s["position_group"] for s in summaries}
    keys = PROFILE_METRICS[summaries[0]["position_group"]] if len(groups) == 1 else [
        "np_goals_p90", "npxg_p90", "xa_p90", "key_passes_p90", "progressive_passes_p90", "dribbles_completed_p90",
        "pass_accuracy_pct", "tackles_won_p90", "interceptions_p90", "pressures_p90"]
    if "GK" in groups and len(groups) > 1:
        notes.append("Comparing a goalkeeper with an outfield player says little about either.")
    elif len(groups) > 1:
        notes.append("They play in different position groups. Percentiles compare each player with his own group.")
    names = [r.name if [x.name for x in refs].count(r.name) == 1 else describe_player(r) for r in refs]
    rows = [{"metric": label, **{n: s[key] for n, s in zip(names, summaries, strict=True)}}
            for label, key in (("Team", "team"), ("Position", "position"), *_SUMMARY_ROWS)
            if any(s[key] is not None for s in summaries)]
    table = []
    by_player = [{m["metric"]: m for m in metric_rows(r.id, keys)} for r in refs]
    for label in dict.fromkeys(label for player in by_player for label in player):
        cells = [player.get(label) for player in by_player]
        known = next(c for c in cells if c)
        rows.append({"metric": f"{label} ({known['unit']})",
                     **{n: c["value"] if c else None for n, c in zip(names, cells, strict=True)},
                     **{f"{n} percentile": c["percentile"] if c else None for n, c in zip(names, cells, strict=True)}})
        table.append({"metric": label, "unit": known["unit"], "group": known["group"],
                      "higher_is_better": known["higher_is_better"], "cells": cells})
    low = [n for n, s in zip(names, summaries, strict=True) if s["minutes"] < store.MIN_MINUTES]
    if low:
        notes.append(f"{join_words(low)} played fewer than {store.MIN_MINUTES} minutes, so no percentiles are given.")
    season = summaries[0]["season"]
    return ToolResult(
        title=f"{join_words(names, 'vs')}, {season}",
        detail=f"Season statistics of {join_words(names)} for {season}. Per-90 values adjust for playing time; "
               "percentiles are within each player's position group, 100 is best.",
        rows=rows, link=f"/players/{refs[0].id}", notes=notes,
        facts={"refs": refs, "names": names, "summaries": summaries, "table": table},
    )


def metric_label(metric: str) -> tuple[str, str] | None:
    """(label, unit) of a rankable metric, or None."""
    from ml_engine.metrics_catalogue import METRIC_BY_KEY

    if metric in TOTALS:
        return TOTALS[metric], "total" if metric != "performance_score" else "0-100"
    if metric in METRIC_BY_KEY:
        found = METRIC_BY_KEY[metric]
        return found.label, "per 90" if found.unit == "per90" else "%"
    return None


def top_players(metric: str = "goals", competition: str | None = None, position_group: str | None = None,
                team: str | None = None, limit: int = 10, lowest: bool = False) -> ToolResult:
    """Ranking by a season total or a per-90 metric."""
    from ml_engine.metrics_catalogue import METRIC_BY_KEY

    described = metric_label(metric)
    if not described:
        return failure("not_found", f"Unknown metric '{metric}'", f"Available: {', '.join([*TOTALS, *METRIC_BY_KEY])}.")
    label, unit = described
    frame, notes, scope = store.season_stats(), [], "the covered leagues"
    if competition:
        league = find_competition(competition)
        if not league:
            return failure("not_found", f"Unknown competition '{competition}'",
                           f"Leagues: {join_words([c.name for c in store.competitions().values()])}.")
        frame, scope = frame[frame["competition_id"] == league.id], the_league(league.name)
        if frame.empty:
            return failure("not_found", f"No player data for {the_league(league.name)}",
                           f"There is no player data for {the_league(league.name)}. {coverage_note()}")
    if team:
        club = resolve_team(team).match
        if not club:
            return failure("not_found", f"No team called '{team}'", f"There is no team called '{team}' in the data.")
        frame, scope = frame[frame["team_id"] == club.id], club.name
        if frame.empty:
            return failure("not_found", f"No player data for {club.name}",
                           f"There is no player data for {club.name}. {coverage_note()}")
    if position_group:
        frame = frame[frame["position_group"] == position_group]
    rate = metric in METRIC_BY_KEY
    if rate or metric == "performance_score":
        frame = frame[frame["minutes"] >= store.MIN_MINUTES]
        notes.append(f"Only players with at least {store.MIN_MINUTES} minutes are ranked.")
    frame = frame[frame[metric].notna()]
    if metric == "performance_score" and frame.empty:
        return failure("unavailable", "Performance scores are not available",
                       "The player models have not been trained yet, so there are no performance scores.")
    if frame.empty:
        return failure("not_found", f"No players to rank by {label_in_text(label)}", f"No player qualifies in {scope}.")
    best_is_low = rate and not METRIC_BY_KEY[metric].higher_is_better
    ranked, limit = frame.sort_values([metric, "minutes"], ascending=[best_is_low != lowest, True]), max(1, min(limit, 25))
    frame = ranked.head(limit)
    if level := int((ranked[metric].iloc[limit:] == frame[metric].iloc[-1]).sum()):
        notes.append(f"{level} more {'player is' if level == 1 else 'players are'} level with the last one listed; "
                     "fewer minutes rank first.")
    column = label if unit == "total" else f"{label} ({unit})"
    decimals = rate or metric in ("xg", "xa", "performance_score")
    rows = [{
        "rank": i, "player": r["name"], "team": r["team"], "league": r["competition"],
        column: _clean(float(r[metric])) if decimals else round(float(r[metric])),
        **({"minutes": round(float(r["minutes"]))} if metric != "minutes" else {}), "matches": int(r["matches"]),
    } for i, (_, r) in enumerate(frame.iterrows(), start=1)]
    season = join_words([short_season(s) for s in store.event_seasons()])
    who = GROUP_NAMES[position_group] if position_group else "players"
    order = "Lowest" if lowest else "Top"
    return ToolResult(
        title=f"{order} {who} by {label_in_text(label)}, {scope}, {season}",
        detail=f"{order} {len(rows)} {who} in {scope} by {label_in_text(label)} ({unit}), season {season}.",
        rows=rows, link=f"/players?sort={metric}", notes=notes,
        facts={"label": label, "unit": unit, "column": column, "scope": scope, "season": season, "who": who,
               "ids": [int(i) for i in frame.index], "metric": metric, "lowest": lowest},
    )


def similar_players(player: str, limit: int = 5, competition: str | None = None) -> ToolResult:
    """Nearest playing profiles from the recommendation engine."""
    found = resolve_player(player)
    if not found.match:
        return unresolved(player, found)
    ref = found.match
    minutes = season_summary(ref.id)["minutes"]
    if minutes < store.MIN_MINUTES:
        return failure("unavailable", f"No similar players for {ref.name}",
                       f"{ref.name} played only {minutes:,} minutes; a comparison needs {store.MIN_MINUTES}.")
    league = find_competition(competition) if competition else None
    from recommendation_engine import similar_players as find_similar

    try:
        hits = find_similar(ref.id, k=max(1, min(limit, 15)), competition_ids=[league.id] if league else None)
    except ModelNotTrained:
        return failure("unavailable", "Similar players are not available",
                       "The player similarity model has not been trained yet.")
    frame, rows = store.season_stats(), []
    for hit in hits:
        s = frame.loc[hit["id"]]
        rows.append({"player": s["name"], "team": s["team"], "league": s["competition"], "position": s["position"],
                     "similarity": round(float(hit["similarity"]), 2), "goals": int(s["goals"]),
                     "assists": int(s["assists"]), "shared_traits": ", ".join(hit["shared_traits"]),
                     "differences": ", ".join(hit["differences"])})
    season = join_words([short_season(s) for s in store.event_seasons()])
    return ToolResult(
        title=f"Players similar to {ref.name}",
        detail=f"Nearest playing profiles to {ref.name} ({ref.team}) by per-90 metrics, {season}. "
               "Similarity runs from 0 to 1.",
        rows=rows, link=f"/players/{ref.id}", notes=_assumption(player, found),
        facts={"ref": ref, "hits": hits, "ids": [h["id"] for h in hits]},
    )


def percentile_phrase(metric: dict[str, Any]) -> str:
    """"key passes (3.61 per 90, 98th percentile)"."""
    value = f"{number(metric['value'])}{'%' if metric['unit'] == '%' else ' per 90'}"
    rank = f", {ordinal(metric['percentile'])} percentile" if metric["percentile"] is not None else ""
    return f"{label_in_text(metric['metric'])} ({value}{rank})"
