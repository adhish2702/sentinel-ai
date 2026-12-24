"""Global explanations, anomalies and monitoring."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.cache import cached
from backend.core.engines import engine
from backend.core.errors import NotFound
from backend.schemas.api import AnomalyOut, AnomalyPage, DriftReport, GlobalExplanation, MonitoringOut, PerformancePoint
from backend.services.reference import match_rows_by_id, reference
from shared.db.models import Anomaly, Job, ModelVersion, Player, PlayerSeasonStats, PredictionLog, User
from shared.registry import ModelNotTrained

LABELS = {
    "match_outcome": "Match outcome", "xg": "Expected goals", "player_clusters": "Player clusters",
    "player_anomaly": "Player anomalies", "match_anomaly": "Match anomalies", "form_sequence": "Form sequence network",
    "role_cnn": "Playing role network", "player_autoencoder": "Player autoencoder",
}
ANOMALY_DISCLAIMER = (
    "An anomaly is a statistical outlier: a performance or match that differs from what is typical in this data. "
    "It is a prompt to look closer, never evidence of wrongdoing."
)


# --------------------------------------------------------------------------- explanations ---
def explainable() -> list[dict[str, str]]:
    names = engine("ml_engine.explainability.global_importance", "explainable_models")()
    return [{"name": n, "label": LABELS.get(n, n.replace("_", " ").capitalize())} for n in names]


def global_explanation(name: str) -> GlobalExplanation:
    if name not in {m["name"] for m in explainable()}:
        raise NotFound("There is no explanation for this model")

    def build() -> GlobalExplanation:
        return GlobalExplanation(**engine("ml_engine.explainability.global_importance", "global_explanation")(name))

    return cached(("explanation", name), build)


# ------------------------------------------------------------------------------ anomalies ---
def anomalies(
    db: Session, *, entity_kind: str | None, method: str | None, direction: str | None, page: int, page_size: int
) -> AnomalyPage:
    conditions = [column == value for column, value in (
        (Anomaly.entity_kind, entity_kind), (Anomaly.method, method), (Anomaly.direction, direction),
    ) if value is not None]
    total = db.scalar(select(func.count()).select_from(Anomaly).where(*conditions)) or 0
    rows = list(db.scalars(
        select(Anomaly).where(*conditions).order_by(Anomaly.score.desc(), Anomaly.id)
        .offset((page - 1) * page_size).limit(page_size)))
    matches = match_rows_by_id(db, (r.match_id for r in rows if r.match_id is not None))
    seasons = _season_rows(db, {r.player_id for r in rows if r.player_id is not None})
    teams = reference(db).teams

    def player(row: Anomaly) -> dict | None:
        options = seasons.get(row.player_id, [])
        match = matches.get(row.match_id)
        if match is not None:
            options = [o for o in options
                       if o.competition_id == match.competition.id and o.season == match.season] or options
        if not options:
            return None
        best = options[0]
        return {"id": best.id, "player_id": best.player_id, "name": best.short_name, "team": teams[best.team_id].name}

    items = [
        AnomalyOut(id=r.id, entity_kind=r.entity_kind, method=r.method, score=r.score, direction=r.direction,
                   summary=r.summary, drivers=r.drivers, player=player(r), match=matches.get(r.match_id))
        for r in rows
    ]
    return AnomalyPage(items=items, total=total, page=page, page_size=page_size, disclaimer=ANOMALY_DISCLAIMER)


def _season_rows(db: Session, player_ids: set[int]) -> dict[int, list]:
    """Season rows per person, most minutes first. A few players appear in two leagues."""
    if not player_ids:
        return {}
    rows = db.execute(
        select(PlayerSeasonStats.id, PlayerSeasonStats.player_id, PlayerSeasonStats.competition_id,
               PlayerSeasonStats.season, PlayerSeasonStats.team_id, Player.short_name)
        .join(Player, Player.id == PlayerSeasonStats.player_id).where(PlayerSeasonStats.player_id.in_(player_ids))
        .order_by(PlayerSeasonStats.minutes.desc()))
    grouped: dict[int, list] = {}
    for row in rows:
        grouped.setdefault(row.player_id, []).append(row)
    return grouped


# ----------------------------------------------------------------------------- monitoring ---
def monitoring(db: Session) -> MonitoringOut:
    drift = engine("mlops.drift", "latest_drift_report")()
    served, median = db.execute(select(
        func.count(PredictionLog.id), func.percentile_cont(0.5).within_group(PredictionLog.latency_ms))).one()
    db.commit()
    return MonitoringOut(
        drift=DriftReport(**drift) if drift else None, performance=_performance(), predictions_served=served,
        median_latency_ms=None if median is None else round(float(median), 1))


def _performance() -> list[PerformancePoint]:
    def build() -> list[PerformancePoint]:
        points = engine("ml_engine.evaluation.monitoring", "monthly_performance")()
        return [PerformancePoint(**p) for p in points]

    try:
        return cached("monthly_performance", build)
    except ModelNotTrained:
        return []  # drift and usage are still worth showing; the page explains the empty chart


def active_models(db: Session) -> list[ModelVersion]:
    return list(db.scalars(select(ModelVersion).where(ModelVersion.is_active).order_by(ModelVersion.name)))


def usage(db: Session) -> dict[str, int]:
    return {
        "users": db.scalar(select(func.count()).select_from(User)) or 0,
        "jobs": db.scalar(select(func.count()).select_from(Job)) or 0,
        "predictions": db.scalar(select(func.count()).select_from(PredictionLog)) or 0,
    }
