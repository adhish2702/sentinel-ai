"""Player lists, player detail and everything built from the recommendation engine."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import pandas as pd
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, defer

from backend.core.cache import cached, ensure_fresh
from backend.core.engines import engine
from backend.core.errors import Invalid, NotFound
from backend.core.text import alphabetical, folded
from backend.schemas.api import (
    ClusterMap,
    HiddenValuePlayer,
    MetricValue,
    Page,
    PlayerDetail,
    PlayerMatchLog,
    PlayerRow,
    RankedPlayer,
    RankIn,
    SimilarPlayer,
)
from backend.services.matches import frame, ratings_for_player, shots_out
from backend.services.reference import get_competition, get_team, reference
from ml_engine.metrics_catalogue import METRIC_BY_KEY, METRIC_KEYS, METRICS, metric_frame
from shared.db.models import Match, Player, PlayerMatchStats, PlayerProfile, PlayerSeasonStats, Shot, Team

MAX_EXTRA_METRICS = 12
MAX_COMPARE = 5
# Rates from a handful of minutes are noise, so leader boards on them need a real sample.
RATE_MIN_MINUTES = 900

SORT_COLUMNS = {
    "name": alphabetical(Player.short_name), "team": alphabetical(Team.name), "position": PlayerSeasonStats.position,
    "matches": PlayerSeasonStats.matches, "starts": PlayerSeasonStats.starts, "minutes": PlayerSeasonStats.minutes,
    "goals": PlayerSeasonStats.goals, "assists": PlayerSeasonStats.assists, "xg": PlayerSeasonStats.xg,
    "xa": PlayerSeasonStats.xa, "performance_score": PlayerProfile.performance_score,
    "hidden_value_index": PlayerProfile.hidden_value_index,
}


# --------------------------------------------------------------------------- metric values ---
def metric_table(db: Session) -> pd.DataFrame:
    """Every catalogue metric for every player season, indexed by season-stats id."""
    def build() -> pd.DataFrame:
        columns = [c for c in PlayerSeasonStats.__table__.columns if c.name != "touch_grid"]
        stats = frame(db, select(*columns).order_by(PlayerSeasonStats.id))
        return metric_frame(stats)[METRIC_KEYS]

    return cached("metric_table", build)


def check_metrics(keys: Iterable[str]) -> list[str]:
    unique = list(dict.fromkeys(k.strip() for k in keys if k.strip()))
    if unknown := [k for k in unique if k not in METRIC_BY_KEY]:
        raise Invalid(f"Unknown metric: {', '.join(unknown[:5])[:200]}")
    if len(unique) > MAX_EXTRA_METRICS:
        raise Invalid(f"At most {MAX_EXTRA_METRICS} metrics can be requested at once")
    return unique


def _metrics_of(table: pd.DataFrame, season_id: int, keys: Sequence[str]) -> dict[str, float | None]:
    if season_id not in table.index:
        return dict.fromkeys(keys)
    row = table.loc[season_id]
    return {k: None if pd.isna(row[k]) else round(float(row[k]), 3) for k in keys}


# ------------------------------------------------------------------------------------ rows ---
def _base() -> Select:
    return (
        select(PlayerSeasonStats, Player, PlayerProfile)
        .join(Player, Player.id == PlayerSeasonStats.player_id)
        .join(Team, Team.id == PlayerSeasonStats.team_id)
        .outerjoin(PlayerProfile, PlayerProfile.season_stats_id == PlayerSeasonStats.id)
        .options(defer(PlayerSeasonStats.touch_grid))
    )


def _row_fields(ref, stats: PlayerSeasonStats, player: Player, profile: PlayerProfile | None) -> dict:
    return {
        "id": stats.id, "player_id": player.id, "name": player.short_name, "full_name": player.name,
        "country": player.country, "position": stats.position, "position_group": stats.position_group,
        "team": ref.teams[stats.team_id], "competition": ref.competitions[stats.competition_id],
        "season": stats.season, "matches": stats.matches, "starts": stats.starts, "minutes": stats.minutes,
        "goals": stats.goals, "assists": stats.assists, "xg": round(stats.xg, 3), "xa": round(stats.xa, 3),
        "performance_score": profile.performance_score if profile else None,
        "cluster_label": profile.cluster_label if profile else None,
    }


def _to_rows(db: Session, query: Select, metrics: Sequence[str] = ()) -> list[PlayerRow]:
    ref = reference(db)
    table = metric_table(db) if metrics else None
    return [
        PlayerRow(**_row_fields(ref, *row), metrics=_metrics_of(table, row[0].id, metrics) if metrics else {})
        for row in db.execute(query)
    ]


def rows_by_id(db: Session, ids: Iterable[int], metrics: Sequence[str] = ()) -> dict[int, PlayerRow]:
    ids = {int(i) for i in ids}
    if not ids:
        return {}
    return {r.id: r for r in _to_rows(db, _base().where(PlayerSeasonStats.id.in_(ids)), metrics)}


def _matching_players(db: Session, search: str) -> list[int]:
    """Person ids whose name contains the text. Matching happens in Python because PostgreSQL's
    ``lower`` depends on the database locale and accents would need an extension."""
    def build() -> list[tuple[int, str]]:
        people = db.execute(select(Player.id, Player.name, Player.short_name))
        return [(p.id, f"{folded(p.name)}\n{folded(p.short_name)}") for p in people]

    needle = folded(search)
    return [player_id for player_id, names in cached("player_names", build) if needle in names]


def _conditions(
    db: Session, *, search: str | None = None, competition_id: int | None = None, season: str | None = None,
    team_id: int | None = None, position_group: str | None = None, cluster: str | None = None,
    min_minutes: int = 0,
) -> list:
    out = []
    if search and search.strip():
        out.append(PlayerSeasonStats.player_id.in_(_matching_players(db, search)))
    if competition_id is not None:
        out.append(PlayerSeasonStats.competition_id == competition_id)
    if season is not None:
        out.append(PlayerSeasonStats.season == season)
    if team_id is not None:
        out.append(PlayerSeasonStats.team_id == team_id)
    if position_group:
        out.append(PlayerSeasonStats.position_group == position_group)
    if cluster:  # a cluster id or its label
        is_id = cluster.isascii() and cluster.isdigit() and len(cluster) < 6
        out.append(PlayerProfile.cluster_id == int(cluster) if is_id else PlayerProfile.cluster_label == cluster)
    if min_minutes:
        out.append(PlayerSeasonStats.minutes >= min_minutes)
    return out


def list_players(
    db: Session, *, sort: str = "performance_score", order: str = "desc", metrics: Iterable[str] = (),
    page: int = 1, page_size: int = 25, **filters,
) -> Page[PlayerRow]:
    keys = check_metrics(metrics)
    if sort not in SORT_COLUMNS and sort not in METRIC_BY_KEY:
        raise Invalid(f"Cannot sort by '{sort[:60]}'. Use one of: {', '.join(SORT_COLUMNS)} or a metric key")
    conditions = _conditions(db, **filters)
    offset = (page - 1) * page_size
    if sort in METRIC_BY_KEY:
        ids = list(db.scalars(_base().with_only_columns(PlayerSeasonStats.id).where(*conditions)))
        values = metric_table(db)[sort].reindex(ids).dropna()
        # players without a value for the metric cannot be ranked on it and are left out
        ranked = values.sort_index().sort_values(ascending=order == "asc", kind="stable")
        chosen = [int(i) for i in ranked.index[offset:offset + page_size]]
        found = rows_by_id(db, chosen, list(dict.fromkeys([*keys, sort])))
        return Page[PlayerRow](items=[found[i] for i in chosen], total=len(ranked), page=page, page_size=page_size)

    total = db.scalar(_base().with_only_columns(func.count(PlayerSeasonStats.id)).where(*conditions)) or 0
    column = SORT_COLUMNS[sort]
    direction = column.asc() if order == "asc" else column.desc()
    query = _base().where(*conditions).order_by(
        direction.nulls_last(), PlayerSeasonStats.minutes.desc(), PlayerSeasonStats.id)
    return Page[PlayerRow](items=_to_rows(db, query.offset(offset).limit(page_size), keys), total=total,
                           page=page, page_size=page_size)


def top_players(
    db: Session, *, metric: str, competition_id: int | None, position_group: str | None, limit: int
) -> list[PlayerRow]:
    chosen = METRIC_BY_KEY.get(metric)
    if chosen is None and (metric not in SORT_COLUMNS or metric in ("name", "team", "position")):
        raise Invalid(f"Players cannot be ranked by '{metric[:60]}'")
    is_rate = chosen is not None and chosen.unit != "total"
    order = "asc" if chosen is not None and not chosen.higher_is_better else "desc"
    return list_players(
        db, sort=metric, order=order, page_size=limit, competition_id=competition_id,
        position_group=position_group, min_minutes=RATE_MIN_MINUTES if is_rate else 0,
    ).items


# ---------------------------------------------------------------------------------- detail ---
def get_season_stats(db: Session, season_id: int) -> tuple[PlayerSeasonStats, Player, PlayerProfile | None]:
    row = db.execute(_base().where(PlayerSeasonStats.id == season_id)).first()
    if row is None:
        raise NotFound("Player not found")
    return tuple(row)


def player_detail(db: Session, season_id: int) -> PlayerDetail:
    ensure_fresh()
    stats, player, profile = get_season_stats(db, season_id)
    in_season = select(Match.id).where(Match.competition_id == stats.competition_id, Match.season == stats.season)
    return PlayerDetail(
        **_row_fields(reference(db), stats, player, profile),
        **_score_explanation(db, season_id, profile),
        role_probabilities=profile.role_probabilities if profile else None,
        hidden_value_index=profile.hidden_value_index if profile else None,
        hidden_value_reasons=list(profile.hidden_value_reasons or []) if profile else [],
        touch_grid=stats.touch_grid,
        shots=shots_out(db, (Shot.player_id == player.id) & Shot.match_id.in_(in_season)),
        match_log=_match_log(db, stats),
    )


def _score_explanation(db: Session, season_id: int, profile: PlayerProfile | None) -> dict:
    """Score breakdown from the recommendation engine, or plain metric values without a profile."""
    if profile is None:
        values = _metrics_of(metric_table(db), season_id, METRIC_KEYS)
        metrics = [MetricValue(key=m.key, label=m.label, group=m.group, unit=m.unit, value=values[m.key],
                               percentile=None) for m in METRICS]
        return {"metric_values": metrics, "score_components": [], "strengths": [], "weaknesses": [],
                "score_explanation": []}
    explained = engine("recommendation_engine", "explain_score")(season_id)
    return {
        "metric_values": explained["metric_values"], "score_components": explained["components"],
        "score_explanation": explained["narrative"], "strengths": explained["strengths"],
        "weaknesses": explained["weaknesses"],
    }


def _match_log(db: Session, stats: PlayerSeasonStats) -> list[PlayerMatchLog]:
    rows = db.execute(
        select(PlayerMatchStats, Match).join(Match, Match.id == PlayerMatchStats.match_id)
        .where(PlayerMatchStats.player_id == stats.player_id, Match.competition_id == stats.competition_id,
               Match.season == stats.season)
        .order_by(Match.date, Match.id)
    ).all()
    ratings, teams = ratings_for_player(db, stats.player_id), reference(db).teams
    log = []
    for played, match in rows:
        is_home = played.team_id == match.home_team_id
        won = match.result == ("H" if is_home else "A")
        log.append(PlayerMatchLog(
            match_id=match.id, date=match.date, is_home=is_home,
            opponent=teams[match.away_team_id if is_home else match.home_team_id],
            result="D" if match.result == "D" else "W" if won else "L", minutes=played.minutes,
            rating=ratings.get((played.player_id, match.id)), goals=played.goals, assists=played.assists,
            xg=round(played.xg, 3), xa=round(played.xa, 3),
        ))
    return log


def compare(db: Session, ids: Sequence[int]) -> list[PlayerDetail]:
    ids = list(dict.fromkeys(ids))
    if not 1 <= len(ids) <= MAX_COMPARE:
        raise Invalid(f"Compare between 1 and {MAX_COMPARE} players")
    return [player_detail(db, i) for i in ids]


# ------------------------------------------------------------------------- recommendations ---
def similar(db: Session, season_id: int, k: int, competition_id: int | None) -> list[SimilarPlayer]:
    get_season_stats(db, season_id)
    if competition_id is not None:
        get_competition(db, competition_id)
    db.commit()  # hand the connection back while the engine works
    ensure_fresh()
    found = engine("recommendation_engine", "similar_players")(
        season_id, k=k, competition_ids=[competition_id] if competition_id is not None else None)
    rows = rows_by_id(db, (f["id"] for f in found))
    return [SimilarPlayer(player=rows[f["id"]], similarity=f["similarity"], shared_traits=f["shared_traits"],
                          differences=f["differences"]) for f in found if f["id"] in rows]


def rank(db: Session, data: RankIn) -> list[RankedPlayer]:
    check_metrics(data.weights)
    if any(not -5 <= w <= 5 for w in data.weights.values()):
        raise Invalid("Weights must be between -5 and 5")
    if not any(data.weights.values()):
        raise Invalid("At least one weight must differ from zero")
    ensure_fresh()
    found = engine("recommendation_engine", "rank_players")(data.weights, data.filters.model_dump(), data.limit)
    rows = rows_by_id(db, (f["id"] for f in found), list(data.weights))
    return [RankedPlayer(rank=f["rank"], player=rows[f["id"]], score=f["score"], contributions=f["contributions"])
            for f in found if f["id"] in rows]


def hidden_value(
    db: Session, position_group: str | None, competition_id: int | None, limit: int
) -> list[HiddenValuePlayer]:
    if competition_id is not None:
        get_competition(db, competition_id)
    ensure_fresh()
    found = engine("recommendation_engine", "hidden_value_players")(
        position_group=position_group, competition_id=competition_id, limit=limit)
    rows = rows_by_id(db, (f["id"] for f in found))
    return [HiddenValuePlayer(player=rows[f["id"]], index=f["index"], reasons=f["reasons"])
            for f in found if f["id"] in rows]


def clusters(db: Session) -> ClusterMap:
    def build() -> ClusterMap:
        raw = engine("recommendation_engine", "cluster_map")()
        rows = rows_by_id(db, (i for c in raw["clusters"] for i in c["examples"]))
        infos = [{**c, "examples": [rows[i] for i in c["examples"] if i in rows]} for c in raw["clusters"]]
        return ClusterMap(**{**raw, "clusters": infos})

    return cached("clusters", build)


def players_of_team(db: Session, team_id: int, season: str, limit: int = 10) -> list[PlayerRow]:
    get_team(db, team_id)
    return list_players(db, team_id=team_id, season=season, page_size=limit).items
