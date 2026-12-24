from __future__ import annotations

from fastapi import APIRouter

from backend.api.deps import ClientIp, CurrentUser, DbSession
from backend.schemas.api import LoginIn, PasswordChange, ProfileUpdate, RegisterIn, TokenOut, UserOut
from backend.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201, summary="Create an analyst account")
def register(data: RegisterIn, db: DbSession, ip: ClientIp) -> TokenOut:
    return auth.register(db, data, ip)


@router.post("/login", summary="Exchange email and password for an access token")
def login(data: LoginIn, db: DbSession, ip: ClientIp) -> TokenOut:
    return auth.login(db, data.email, data.password, ip)


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me", summary="Update the display name or preferences")
def update_me(data: ProfileUpdate, db: DbSession, user: CurrentUser) -> UserOut:
    return UserOut.model_validate(auth.update_profile(db, user, data))


@router.post("/change-password", summary="Change the password; all earlier tokens stop working")
def change_password(data: PasswordChange, db: DbSession, user: CurrentUser) -> TokenOut:
    return auth.change_password(db, user, data)
