from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from backend.api.deps import DbSession, PageQuery, PageSizeQuery
from backend.schemas.api import AnomalyPage, GlobalExplanation
from backend.services import insights

router = APIRouter()


@router.get("/explain/models", tags=["explain"])
def explainable_models() -> list[dict[str, str]]:
    return insights.explainable()


@router.get("/explain/models/{name}", tags=["explain"], summary="Which features drive a model overall")
def global_explanation(name: str) -> GlobalExplanation:
    return insights.global_explanation(name)


@router.get("/anomalies", tags=["anomalies"], summary="Statistical outliers, most unusual first")
def anomalies(
    db: DbSession, entity_kind: Literal["player_match", "player_season", "match"] | None = None,
    method: Literal["isolation_forest", "autoencoder"] | None = None,
    direction: Annotated[str | None, Query(max_length=24)] = None, page: PageQuery = 1, page_size: PageSizeQuery = 25,
) -> AnomalyPage:
    return insights.anomalies(
        db, entity_kind=entity_kind, method=method, direction=direction, page=page, page_size=page_size)
