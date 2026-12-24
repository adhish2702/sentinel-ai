"""Similarity, ranking, hidden value and score explanations on top of the active player models.

Ids are ``player_season_stats.id``. Statistics come from the database and the fitted scalers and
clusters from the registry, so results follow both a new ingestion and a newly activated model.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sqlalchemy import text

from ml_engine.metrics_catalogue import METRIC_BY_KEY, METRICS, metric_frame
from recommendation_engine.config import COMPONENTS, GROUP_NAMES, MIN_MINUTES, ROLE_WEIGHTS, role_of
from recommendation_engine.scoring import percentile_frame, performance, rank
from recommendation_engine.styles import add_style_features, assign, style_label
from shared.db.session import get_engine
from shared.registry import load_active

_CHECK_EVERY_SECONDS = 30.0
_QUERY = """
    select s.*, p.name, p.short_name, t.name as team, c.name as competition
    from player_season_stats s join players p on p.id = s.player_id join teams t on t.id = s.team_id
    join competitions c on c.id = s.competition_id order by s.id"""


@dataclass
class PlayerBook:
    """Everything the public functions need, computed once per data and model version."""

    frame: pd.DataFrame
    percentiles: pd.DataFrame
    components: pd.DataFrame
    scores: pd.Series
    styles: pd.DataFrame
    vectors: dict[str, pd.DataFrame]  # position group -> style vectors of players with enough minutes
    bundle: dict
    version: str
    report: dict


def build_book(season_stats: pd.DataFrame, bundle: dict, version: str = "", report: dict | None = None) -> PlayerBook:
    frame = add_style_features(metric_frame(season_stats))
    percentiles = percentile_frame(frame)
    enough = frame[frame["minutes"] >= MIN_MINUTES]
    scores, components = performance(enough, percentiles.loc[enough.index])
    vectors = {g: parts["similarity_scaler"].transform(enough[enough["position_group"] == g])
               for g, parts in bundle["groups"].items()}
    return PlayerBook(frame, percentiles, components, scores.round(1), assign(bundle, enough), vectors, bundle, version,
                      report or {})


_lock = threading.Lock()
_book: PlayerBook | None = None
_signature: tuple | None = None
_checked_at = 0.0


def _current() -> PlayerBook:
    global _book, _signature, _checked_at
    row, bundle = load_active("player_clusters")
    with _lock:
        now = time.monotonic()
        if _book is not None and _book.version == row.version and now - _checked_at < _CHECK_EVERY_SECONDS:
            return _book
        with get_engine().connect() as connection:
            signature = (row.version, *connection.execute(
                text("select count(*), max(id), sum(minutes) from player_season_stats")).one())
            if _book is None or signature != _signature:
                _book = build_book(pd.read_sql(text(_QUERY), connection), bundle, row.version, row.report)
                _signature = signature
        _checked_at = now
        return _book


def _require(book: PlayerBook, player_id: int) -> pd.Series:
    if player_id not in book.frame.index:
        raise LookupError(f"No player season with id {player_id}")
    return book.frame.loc[player_id]


def _amount(key: str, value: float) -> str:
    if key in METRIC_BY_KEY:
        return f"{value:.0f}%" if METRIC_BY_KEY[key].unit == "percent" else f"{value:.2f}"
    return f"{value:.0f}%"


# ------------------------------------------------------------------------------- similarity ---
def similar_in(book: PlayerBook, player_id: int, k: int = 10, competition_ids: list[int] | None = None,
               min_minutes: int = MIN_MINUTES) -> list[dict]:
    player = _require(book, player_id)
    group = player["position_group"]
    vectors = book.vectors[group]
    if player_id not in vectors.index:
        return []
    others = book.frame.loc[vectors.index]
    keep = (others["minutes"] >= min_minutes) & (others["player_id"] != player["player_id"])
    if competition_ids:
        keep &= others["competition_id"].isin(competition_ids)
    target, pool = vectors.loc[player_id], vectors[keep.to_numpy()]
    length = np.linalg.norm(target)
    if pool.empty or length == 0:
        return []
    cosine = pool.to_numpy() @ target.to_numpy() / (np.linalg.norm(pool.to_numpy(), axis=1) * length + 1e-12)
    order = np.argsort(-cosine, kind="stable")[:k]
    return [{"id": int(pool.index[i]), "similarity": round(float(np.clip(cosine[i], 0, 1)), 4),
             **_compare(book, player_id, int(pool.index[i]), target, pool.iloc[i])} for i in order]


def _compare(book: PlayerBook, a: int, b: int, za: pd.Series, zb: pd.Series) -> dict:
    """Traits both have in common and the clearest differences, with the numbers behind them."""
    first, second = book.frame.loc[a], book.frame.loc[b]
    shared = []
    strength = pd.Series(np.where(za * zb > 0, np.minimum(za.abs(), zb.abs()), 0.0), index=za.index)
    for key in strength.sort_values(ascending=False).index[:4]:
        if strength[key] < 0.5:
            break
        shared.append(f"{'High' if za[key] > 0 else 'Low'} {_lower(style_label(key))} "
                      f"({_amount(key, first[key])} and {_amount(key, second[key])})")
    gap = zb - za
    differences = []
    for key in gap.abs().sort_values(ascending=False).index[:3]:
        if abs(gap[key]) < 0.75 or np.isnan(first[key]) or np.isnan(second[key]):
            continue
        differences.append(f"{'Higher' if gap[key] > 0 else 'Lower'} {_lower(style_label(key))} "
                           f"({_amount(key, second[key])} against {_amount(key, first[key])})")
    return {"shared_traits": shared, "differences": differences}


def _lower(label: str) -> str:
    """Lower-case the first letter unless the word is an abbreviation such as xG."""
    return label if label[:2].isupper() or label.startswith("x") else label[0].lower() + label[1:]


def similar_players(player_id: int, k: int = 10, competition_ids: list[int] | None = None,
                    min_minutes: int = MIN_MINUTES) -> list[dict]:
    """Closest playing styles in the same position group: ``[{id, similarity, shared_traits, differences}]``.

    Only players with at least 900 minutes have a style. For anyone below that the list is empty.
    """
    return similar_in(_current(), int(player_id), k, competition_ids, min_minutes)


# ---------------------------------------------------------------------------------- ranking ---
def rank_in(book: PlayerBook, weights: dict[str, float], filters: dict | None = None, limit: int = 25) -> list[dict]:
    filters = filters or {}
    frame = book.frame
    minimum = filters.get("min_minutes")
    keep = frame["minutes"] >= (MIN_MINUTES if minimum is None else minimum)
    if filters.get("max_minutes") is not None:
        keep &= frame["minutes"] <= filters["max_minutes"]
    if filters.get("position_groups"):
        keep &= frame["position_group"].isin(filters["position_groups"])
    if filters.get("competition_ids"):
        keep &= frame["competition_id"].isin(filters["competition_ids"])
    if filters.get("cluster_labels"):
        labels = book.styles["cluster_label"].reindex(frame.index)
        keep &= labels.isin(filters["cluster_labels"])
    return rank(frame[keep], book.percentiles, weights, limit)


def rank_players(weights: dict[str, float], filters: dict | None = None, limit: int = 25) -> list[dict]:
    """Rank by user weights on catalogue metrics: ``[{id, rank, score, contributions}]``.

    ``filters`` has the fields of ``api.RankFilters``. Percentiles are within each player's position
    group, and 100 is always the good end, also for metrics where lower is better.
    """
    return rank_in(_current(), weights, filters, limit)


def hidden_value_players(position_group: str | None = None, competition_id: int | None = None,
                         limit: int = 25) -> list[dict]:
    """Strong underlying output with little exposure: ``[{id, index, reasons}]``. Not a market value."""
    query = """
        select f.season_stats_id as id, f.hidden_value_index as index, f.hidden_value_reasons as reasons
        from player_profiles f join player_season_stats s on s.id = f.season_stats_id
        where f.hidden_value_index is not null
          and (cast(:grp as text) is null or s.position_group = :grp)
          and (cast(:comp as integer) is null or s.competition_id = :comp)
        order by f.hidden_value_index desc, f.season_stats_id limit :lim"""
    load_active("player_clusters")  # raises ModelNotTrained instead of returning an empty list
    with get_engine().connect() as connection:
        rows = connection.execute(text(query), {"grp": position_group, "comp": competition_id, "lim": limit})
        return [dict(r._mapping) for r in rows]


# ----------------------------------------------------------------------------- explanations ---
def explain_in(book: PlayerBook, player_id: int) -> dict:
    player = _require(book, player_id)
    percentiles = book.percentiles.loc[player_id]
    group, scored = player["position_group"], player_id in book.scores.index
    metric_values = [{
        "key": m.key, "label": m.label, "group": m.group, "unit": m.unit,
        "value": None if np.isnan(player[m.key]) else round(float(player[m.key]), 3),
        "percentile": None if not scored or np.isnan(percentiles[m.key]) else round(float(percentiles[m.key]), 1),
    } for m in METRICS]
    if not scored:
        return {"score": None, "components": [], "strengths": [], "weaknesses": [], "metric_values": metric_values,
                "narrative": [f"{player['short_name']} played {player['minutes']:,.0f} minutes. Scores need at least "
                              f"{MIN_MINUTES}, because rates from fewer minutes are too noisy."]}

    role = role_of(player["position"])
    weights = {k: w for k, w in ROLE_WEIGHTS[role].items() if not np.isnan(book.components.at[player_id, k])}
    total = sum(weights.values())
    components = sorted(({
        "key": k, "label": COMPONENTS[k][0], "score": round(float(book.components.at[player_id, k]), 1),
        "weight": round(w / total, 3), "contribution": round(float(book.components.at[player_id, k]) * w / total, 1),
    } for k, w in weights.items()), key=lambda c: -c["contribution"])
    score = float(book.scores[player_id])

    importance = _metric_importance(role)
    judged = percentiles[[k for k in importance if not np.isnan(percentiles[k])]]
    plural = GROUP_NAMES[group]
    # rank by distance from average, weighted by how much the metric matters in this role
    pull = (judged - 50) * pd.Series(importance).reindex(judged.index).pow(0.5)
    strengths = [_sentence(k, player[k], judged[k], plural) for k in pull.sort_values(ascending=False).index
                 if judged[k] >= 75][:5]
    weaknesses = [_sentence(k, player[k], judged[k], plural) for k in pull.sort_values().index if judged[k] <= 30][:4]

    same_group = book.frame.loc[book.scores.index, "position_group"] == group
    peers = book.scores[same_group.to_numpy()]
    top, bottom = components[0], min(components, key=lambda c: c["score"])
    field = f"the {len(peers)} {plural} with at least {MIN_MINUTES} minutes"
    standing = (f"the highest of {field}" if score >= peers.max()
                else f"higher than {min(99, 100 * (peers < score).mean()):.0f}% of {field}")
    narrative = [
        f"{player['short_name']} scores {score:.1f} out of 100, {standing}.",
        f"The score is a weighted average for the role of {role}. {top['label']} adds most: {top['score']:.0f} out of 100 "
        f"with a weight of {100 * top['weight']:.0f}%.",
        f"The lowest component is {_lower(bottom['label'])} at {bottom['score']:.0f}, with a weight of "
        f"{100 * bottom['weight']:.0f}%.",
        f"Playing style: {_lower(book.styles.at[player_id, 'cluster_label'])}.",
    ]
    if player["minutes"] < 1500:
        narrative.append(f"Based on {player['minutes']:,.0f} minutes, so treat small differences with care.")
    return {"score": score, "components": components, "narrative": narrative, "strengths": strengths,
            "weaknesses": weaknesses, "metric_values": metric_values}


def _metric_importance(role: str) -> dict[str, float]:
    """How much each metric counts in the score of a role."""
    out: dict[str, float] = {}
    for component, weight in ROLE_WEIGHTS[role].items():
        if weight < 0.1:
            continue
        for metric, share in COMPONENTS[component][1].items():
            out[metric] = out.get(metric, 0.0) + weight * share
    return out


def _sentence(key: str, value: float, percentile: float, plural: str) -> str:
    metric = METRIC_BY_KEY[key]
    amount = f"{value:.0f}%" if metric.unit == "percent" else f"{value:.2f} per 90"
    side = f"better than {min(99, percentile):.0f}%" if percentile >= 50 else f"worse than {min(99, 100 - percentile):.0f}%"
    return f"{metric.label}: {amount}, {side} of {plural}"


def explain_score(player_id: int) -> dict:
    """``{score, components, narrative, strengths, weaknesses, metric_values}`` for one player season."""
    return explain_in(_current(), int(player_id))


def cluster_map() -> dict:
    """``api.ClusterMap`` with player ids in ``examples``: the caller turns them into player rows."""
    book = _current()
    frame = book.frame.loc[book.styles.index]
    clusters = []
    for group, parts in book.bundle["groups"].items():
        rows = book.styles.index[(frame["position_group"] == group).to_numpy()]
        z = parts["scaler"].transform(frame.loc[rows])
        distance = np.linalg.norm(z.to_numpy() - parts["kmeans"].cluster_centers_[parts["kmeans"].predict(z.to_numpy())], axis=1)
        for cluster in parts["clusters"]:
            members = (book.styles.loc[rows, "cluster_id"] == cluster["id"]).to_numpy()
            # typical members first, preferring regulars whose names say something
            typicality = pd.Series(distance[members], index=rows[members]).rank(pct=True)
            regulars = frame.loc[rows[members], "minutes"].rank(pct=True) + book.scores[rows[members]].rank(pct=True)
            examples = (typicality - 0.75 * regulars).sort_values().index[:5]
            clusters.append({**cluster, "size": int(members.sum()), "examples": [int(i) for i in examples]})
    points = [{"id": int(i), "name": frame.at[i, "short_name"], "team": frame.at[i, "team"],
               "position_group": frame.at[i, "position_group"], "cluster_id": int(book.styles.at[i, "cluster_id"]),
               "x": round(float(book.styles.at[i, "pca_x"]), 3), "y": round(float(book.styles.at[i, "pca_y"]), 3),
               "performance_score": float(book.scores[i])} for i in book.styles.index]
    return {"clusters": clusters, "points": points, "silhouette": book.report["silhouette"],
            "explained_variance": book.report["map"]["explained_variance"], "model_version": book.version}


__all__ = ["cluster_map", "explain_score", "hidden_value_players", "rank_players", "similar_players"]
