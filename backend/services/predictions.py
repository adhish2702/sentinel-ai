"""Match predictions: engine output joined with teams, form and head-to-head, and logged."""

from __future__ import annotations

import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.cache import ensure_fresh
from backend.core.engines import engine
from backend.core.errors import Invalid
from backend.core.jsonsafe import json_safe
from backend.schemas.api import MatchPredictionOut, ModelComparison, PredictionExplanation, PredictionIn
from backend.services.reference import get_competition, get_team, head_to_head, recent_matches
from backend.services.teams import latest_competition
from shared.db.models import ModelVersion, PredictionLog, User
from shared.registry import ModelNotTrained

log = logging.getLogger("sentinel.predictions")
DISCLAIMER = (
    "Probabilities are statistical estimates from past results. They do not know about injuries, line-ups or "
    "transfers, and they are not betting advice."
)


def _fixture(db: Session, data: PredictionIn) -> tuple[int, int, int]:
    if data.home_team_id == data.away_team_id:
        raise Invalid("Choose two different teams")
    home, away = get_team(db, data.home_team_id), get_team(db, data.away_team_id)
    competition_id = data.competition_id or latest_competition(db, home.id)
    if competition_id is None:
        raise Invalid(f"{home.name} has no matches to learn from")
    get_competition(db, competition_id)
    return home.id, away.id, competition_id


def predict(db: Session, user: User, data: PredictionIn) -> MatchPredictionOut:
    ensure_fresh()
    home_id, away_id, competition_id = _fixture(db, data)
    user_id = user.id
    db.commit()  # hand the connection back while the engine works
    started = time.perf_counter()
    try:
        raw = engine("ml_engine.prediction.match", "predict_match")(home_id, away_id, competition_id)
    except ValueError as exc:
        raise Invalid(str(exc)) from exc
    latency_ms = round(1000 * (time.perf_counter() - started), 2)
    features = raw.pop("features")
    db.add(PredictionLog(
        user_id=user_id, home_team_id=home_id, away_team_id=away_id, model_version=raw["model_version"],
        features=json_safe(features), latency_ms=latency_ms, output=json_safe(
            {k: raw[k] for k in ("probabilities", "expected_home_goals", "expected_away_goals")}
            | {"competition_id": competition_id}),
    ))
    db.commit()
    return MatchPredictionOut(
        **raw, home_team=get_team(db, home_id), away_team=get_team(db, away_id),
        competition=get_competition(db, competition_id), disclaimer=DISCLAIMER,
        form={"home": recent_matches(db, team_id=home_id, limit=5), "away": recent_matches(db, team_id=away_id, limit=5)},
        head_to_head=head_to_head(db, home_id, away_id),
    )


def explain(db: Session, data: PredictionIn) -> PredictionExplanation:
    ensure_fresh()
    home_id, away_id, competition_id = _fixture(db, data)
    db.commit()
    try:
        return PredictionExplanation(
            **engine("ml_engine.prediction.match", "explain_match")(home_id, away_id, competition_id))
    except ValueError as exc:
        raise Invalid(str(exc)) from exc


def comparison(db: Session) -> ModelComparison:
    """Held-out metrics of every algorithm, stored with the active version when it was trained."""
    row = db.scalar(select(ModelVersion).where(ModelVersion.name == "match_outcome", ModelVersion.is_active))
    if row is None:
        raise ModelNotTrained("No match outcome model is active. An administrator can train one on the Models page.")
    return ModelComparison(**{**row.report, "version": row.version, "trained_at": row.trained_at})
