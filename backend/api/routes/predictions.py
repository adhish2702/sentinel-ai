from __future__ import annotations

from fastapi import APIRouter

from backend.api.deps import CurrentUser, DbSession
from backend.schemas.api import MatchPredictionOut, ModelComparison, PredictionExplanation, PredictionIn
from backend.services import predictions

router = APIRouter(prefix="/predictions", tags=["predictions"])


@router.post("", summary="Predict a fixture with every trained algorithm")
def predict(db: DbSession, user: CurrentUser, data: PredictionIn) -> MatchPredictionOut:
    return predictions.predict(db, user, data)


@router.post("/explain", summary="SHAP and LIME explanation of one prediction")
def explain(db: DbSession, data: PredictionIn) -> PredictionExplanation:
    return predictions.explain(db, data)


@router.get("/models", summary="Held-out metrics of the algorithms and baselines")
def models(db: DbSession) -> ModelComparison:
    return predictions.comparison(db)
