"""Dependencies shared by all routes."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.core.errors import Forbidden, Unauthorized
from backend.core.security import decode_access_token, token_matches_user
from shared.db import SessionLocal
from shared.db.models import User

_bearer = HTTPBearer(auto_error=False, description="Access token from POST /auth/login")


async def db_slot(request: Request) -> AsyncIterator[None]:
    """Lets only as many requests near the database as there are connections. A request changes threads
    several times while it holds its connection: without this limit, waiting requests could hold every
    connection that the busy threads are waiting for, and nothing would move until the pool gives up."""
    async with request.app.state.db_slots:
        yield


def get_db(_: Annotated[None, Depends(db_slot, scope="function")]) -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()  # rolls back whatever the service did not commit


# "function": closed before the answer is sent, so that a slow download does not hold a connection
DbSession = Annotated[Session, Depends(get_db, scope="function")]


def current_user(
    db: DbSession, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    if credentials is None:
        raise Unauthorized
    claims = decode_access_token(credentials.credentials)
    user = db.get(User, int(claims["sub"])) if str(claims["sub"]).isdigit() else None
    # role and activity always come from the database, never from the token
    if user is None or not user.is_active or not token_matches_user(claims, user):
        raise Unauthorized("Invalid access token")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def admin_user(user: CurrentUser) -> User:
    if user.role != "admin":
        raise Forbidden("Administrator access is required")
    return user


AdminUser = Annotated[User, Depends(admin_user)]


def client_ip(request: Request) -> str:
    # X-Forwarded-For is only honoured when uvicorn runs with --proxy-headers and trusted IPs
    return request.client.host if request.client else "unknown"


ClientIp = Annotated[str, Depends(client_ip)]

SeasonQuery = Annotated[str | None, Query(pattern=r"^\d{4}/\d{4}$", examples=["2015/2016"])]
IdQuery = Annotated[int | None, Query(ge=1, le=2_147_483_647)]
PageQuery = Annotated[int, Query(ge=1, le=10_000)]
PageSizeQuery = Annotated[int, Query(ge=1, le=100)]
SearchQuery = Annotated[str | None, Query(max_length=80)]
