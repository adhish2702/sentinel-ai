"""Chat sessions with the AI analyst, and written reports."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.cache import ensure_fresh
from backend.core.config import get_backend_settings
from backend.core.engines import engine
from backend.core.errors import Invalid, NotFound
from backend.core.jsonsafe import json_safe
from backend.core.ratelimit import limiter
from backend.schemas.api import AnalystStatus, ChatMessageOut, ChatSessionDetail, ScoutingReport
from backend.services.matches import get_match
from backend.services.players import get_season_stats
from shared.config import get_settings
from shared.db.models import ChatMessage, ChatSession, User

NEW_SESSION = "New conversation"
HISTORY_MESSAGES = 12
META_FIELDS = ("sources", "provider", "is_fallback", "suggestions")


def _limit(user_id: int) -> None:
    """Questions and reports can call a paid language model."""
    key = f"analyst:{user_id}"
    limiter.check(key, get_backend_settings().analyst_messages_per_minute, 60)
    limiter.hit(key)


def status() -> AnalystStatus:
    provider = engine("nlp_engine.providers", "get_provider")()
    index = engine("nlp_engine.retrieval.index", "index_status")()
    return AnalystStatus(
        provider=provider.name, model=provider.model, is_fallback=provider.is_fallback, message=provider.message,
        embedding_model=index.get("embedding_model") or get_settings().embedding_model,
        indexed_documents=index.get("documents", 0))


def list_sessions(db: Session, user: User) -> list[ChatSession]:
    return list(db.scalars(select(ChatSession).where(ChatSession.user_id == user.id)
                           .order_by(ChatSession.created_at.desc()).limit(200)))


def create_session(db: Session, user: User) -> ChatSession:
    row = ChatSession(user_id=user.id, title=NEW_SESSION)
    db.add(row)
    db.commit()
    return row


def get_session(db: Session, user: User, session_id: uuid.UUID) -> ChatSession:
    row = db.get(ChatSession, session_id)
    if row is None or row.user_id != user.id:
        raise NotFound("Conversation not found")
    return row


def to_out(message: ChatMessage) -> ChatMessageOut:
    meta = {k: message.meta[k] for k in META_FIELDS if k in message.meta}
    return ChatMessageOut(id=message.id, role=message.role, content=message.content, created_at=message.created_at,
                          **meta)


def session_detail(db: Session, user: User, session_id: uuid.UUID) -> ChatSessionDetail:
    row = get_session(db, user, session_id)
    return ChatSessionDetail(id=row.id, title=row.title, created_at=row.created_at,
                             messages=[to_out(m) for m in row.messages])


def delete_session(db: Session, user: User, session_id: uuid.UUID) -> None:
    db.delete(get_session(db, user, session_id))
    db.commit()


def ask(db: Session, user: User, session_id: uuid.UUID, content: str) -> ChatMessageOut:
    """Answer a question. Both messages are stored together, so a failure leaves no loose question."""
    question = content.strip()
    if not question:
        raise Invalid("Type a question first")
    get_session(db, user, session_id)
    _limit(user.id)
    recent = db.scalars(select(ChatMessage).where(ChatMessage.session_id == session_id)
                        .order_by(ChatMessage.id.desc()).limit(HISTORY_MESSAGES)).all()
    history = [{"role": m.role, "content": m.content} for m in reversed(recent)]
    asked_at = dt.datetime.now(dt.UTC)
    db.commit()  # an answer can take many seconds; do not keep a connection for it
    ensure_fresh()
    raw = engine("nlp_engine.chatbot.analyst", "answer")(question, history)

    session = db.get(ChatSession, session_id, populate_existing=True)
    if session is None:
        raise NotFound("The conversation was deleted while the answer was written")
    if session.title == NEW_SESSION:
        session.title = question if len(question) <= 80 else f"{question[:77].rstrip()}..."
    reply = ChatMessage(session_id=session_id, role="assistant", content=raw["content"],
                        meta=json_safe({k: raw[k] for k in META_FIELDS if k in raw}))
    db.add(ChatMessage(session_id=session_id, role="user", content=question, meta={}, created_at=asked_at))
    db.flush()  # the question gets the lower id
    db.add(reply)
    db.commit()
    return to_out(reply)


def _report(function: str, entity_id: int) -> ScoutingReport:
    ensure_fresh()
    try:
        return ScoutingReport(**engine("nlp_engine.chatbot.reports", function)(entity_id))
    except LookupError as exc:
        raise NotFound(str(exc)) from exc
    except ValueError as exc:
        raise Invalid(str(exc)) from exc


def player_report(db: Session, user: User, season_id: int) -> ScoutingReport:
    get_season_stats(db, season_id)
    _limit(user.id)
    db.commit()
    return _report("scouting_report", season_id)


def match_report(db: Session, user: User, match_id: int) -> ScoutingReport:
    get_match(db, match_id)
    _limit(user.id)
    db.commit()
    return _report("match_summary", match_id)
