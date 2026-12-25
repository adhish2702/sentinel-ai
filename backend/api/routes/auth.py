from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks

from backend.api.deps import ClientIp, CurrentUser, DbSession
from backend.schemas.api import (
    LoginIn,
    PasswordChange,
    PasswordForgotten,
    PasswordReset,
    ProfileUpdate,
    RegisterIn,
    ResetLinkOut,
    TokenOut,
    UserOut,
)
from backend.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201, summary="Create an analyst account")
def register(data: RegisterIn, db: DbSession, ip: ClientIp) -> TokenOut:
    return auth.register(db, data, ip)


@router.post("/login", summary="Exchange email and password for an access token")
def login(data: LoginIn, db: DbSession, ip: ClientIp) -> TokenOut:
    return auth.login(db, data.email, data.password, ip)


@router.post("/forgot-password", status_code=202, summary="Send a link that sets a new password")
def forgot_password(data: PasswordForgotten, ip: ClientIp, tasks: BackgroundTasks) -> ResetLinkOut:
    answer = auth.accept_reset_request(data.email, ip)
    # after the answer, so that its timing does not show whether the account exists
    tasks.add_task(auth.send_reset_link, data.email)
    return answer


@router.post("/reset-password", summary="Set a new password with the token of a reset link")
def reset_password(data: PasswordReset, db: DbSession) -> TokenOut:
    return auth.reset_password(db, data)


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me", summary="Update the display name or preferences")
def update_me(data: ProfileUpdate, db: DbSession, user: CurrentUser) -> UserOut:
    return UserOut.model_validate(auth.update_profile(db, user, data))


@router.post("/change-password", summary="Change the password; all earlier tokens stop working")
def change_password(data: PasswordChange, db: DbSession, user: CurrentUser) -> TokenOut:
    return auth.change_password(db, user, data)
