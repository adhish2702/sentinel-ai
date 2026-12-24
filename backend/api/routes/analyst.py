from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter

from backend.api.deps import CurrentUser, DbSession
from backend.schemas.api import (
    AnalystStatus,
    ChatMessageIn,
    ChatMessageOut,
    ChatSessionDetail,
    ChatSessionOut,
    ScoutingReport,
)
from backend.services import analyst

router = APIRouter(tags=["analyst"])


@router.get("/analyst/status")
def status() -> AnalystStatus:
    return analyst.status()


@router.get("/analyst/sessions")
def list_sessions(db: DbSession, user: CurrentUser) -> list[ChatSessionOut]:
    return analyst.list_sessions(db, user)


@router.post("/analyst/sessions", status_code=201)
def create_session(db: DbSession, user: CurrentUser) -> ChatSessionOut:
    return analyst.create_session(db, user)


@router.get("/analyst/sessions/{session_id}")
def session_detail(db: DbSession, user: CurrentUser, session_id: UUID) -> ChatSessionDetail:
    return analyst.session_detail(db, user, session_id)


@router.delete("/analyst/sessions/{session_id}", status_code=204)
def delete_session(db: DbSession, user: CurrentUser, session_id: UUID) -> None:
    analyst.delete_session(db, user, session_id)


@router.post("/analyst/sessions/{session_id}/messages", summary="Ask a question; returns the answer")
def ask(db: DbSession, user: CurrentUser, session_id: UUID, data: ChatMessageIn) -> ChatMessageOut:
    return analyst.ask(db, user, session_id, data.content)


@router.post("/players/{player_id}/report", tags=["players"], summary="Write a scouting report")
def player_report(db: DbSession, user: CurrentUser, player_id: int) -> ScoutingReport:
    return analyst.player_report(db, user, player_id)


@router.post("/matches/{match_id}/summary", tags=["matches"], summary="Write a match summary")
def match_summary(db: DbSession, user: CurrentUser, match_id: int) -> ScoutingReport:
    return analyst.match_report(db, user, match_id)
