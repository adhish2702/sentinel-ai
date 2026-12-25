"""Accounts: registration, login, profile and administration."""

from __future__ import annotations

import json
import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core import mail
from backend.core.config import get_backend_settings
from backend.core.errors import Conflict, Forbidden, Invalid, NotFound, Unauthorized
from backend.core.ratelimit import limiter
from backend.core.security import (
    create_access_token,
    create_reset_token,
    decode_reset_token,
    hash_password,
    needs_rehash,
    token_matches_user,
    verify_password,
)
from backend.schemas.api import (
    PasswordChange,
    PasswordReset,
    ProfileUpdate,
    RegisterIn,
    ResetLinkOut,
    TokenOut,
    UserAdminUpdate,
    UserOut,
)
from shared.config import get_settings
from shared.db import session_scope
from shared.db.models import User

log = logging.getLogger("sentinel.auth")
MAX_PREFERENCES_BYTES = 8 * 1024
BAD_LOGIN = "Incorrect email or password"
BAD_RESET_LINK = "This link has expired or was already used."


def normalise_email(email: str) -> str:
    return email.strip().lower()


def issue_token(user: User) -> TokenOut:
    token, expires_in = create_access_token(user)
    return TokenOut(access_token=token, expires_in=expires_in, user=UserOut.model_validate(user))


def register(db: Session, data: RegisterIn, ip: str) -> TokenOut:
    if not get_settings().allow_registration:
        raise Forbidden("Registration is disabled. Ask an administrator for an account.")
    key = f"register:{ip}"
    limiter.check(key, get_backend_settings().registrations_per_ip_per_hour, 3600)
    limiter.hit(key)
    name = data.display_name.strip()
    if len(name) < 2:
        raise Invalid("The display name is too short")
    user = User(
        email=normalise_email(data.email), display_name=name, password_hash=hash_password(data.password),
        role="analyst", is_active=True, preferences={},
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("An account with this email already exists") from exc
    log.info("user registered", extra={"user_id": user.id})
    return issue_token(user)


def login(db: Session, email: str, password: str, ip: str) -> TokenOut:
    settings = get_backend_settings()
    email = normalise_email(email)
    ip_key, account_key = f"login-ip:{ip}", f"login:{ip}:{email}"
    limiter.check(ip_key, settings.login_attempts_per_ip, settings.login_window_seconds)
    limiter.check(account_key, settings.login_failures_per_account, settings.login_window_seconds)
    limiter.hit(ip_key)

    user = db.scalar(select(User).where(User.email == email))
    # Same work and same answer for an unknown email, a wrong password and a disabled account.
    valid = verify_password(password, user.password_hash if user else None)
    if user is None or not valid or not user.is_active:
        limiter.hit(account_key)
        log.warning("login failed", extra={"client_ip": ip})
        raise Unauthorized(BAD_LOGIN)
    limiter.reset(account_key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        db.commit()
    return issue_token(user)


def update_profile(db: Session, user: User, data: ProfileUpdate) -> User:
    if data.display_name is not None:
        name = data.display_name.strip()
        if len(name) < 2:
            raise Invalid("The display name is too short")
        user.display_name = name
    if data.preferences is not None:
        if len(json.dumps(data.preferences)) > MAX_PREFERENCES_BYTES:
            raise Invalid("Preferences are too large")
        user.preferences = data.preferences
    db.commit()
    return user


def change_password(db: Session, user: User, data: PasswordChange) -> TokenOut:
    settings = get_backend_settings()
    key = f"password:{user.id}"
    limiter.check(key, settings.login_failures_per_account, settings.login_window_seconds)
    if not verify_password(data.current_password[:1024], user.password_hash):
        limiter.hit(key)
        raise Invalid("The current password is incorrect")
    if data.new_password == data.current_password:
        raise Invalid("The new password must differ from the current one")
    user.password_hash = hash_password(data.new_password)
    db.commit()
    log.info("password changed", extra={"user_id": user.id})
    return issue_token(user)


def accept_reset_request(email: str, ip: str) -> ResetLinkOut:
    """Counts unknown addresses too: the limit must not show which ones have an account."""
    settings = get_backend_settings()
    ip_key, account_key = f"reset-ip:{ip}", f"reset:{normalise_email(email)}"
    limiter.check(ip_key, settings.password_resets_per_ip_per_hour, 3600)
    limiter.check(account_key, settings.password_resets_per_account_per_hour, 3600)
    limiter.hit(ip_key)
    limiter.hit(account_key)
    return ResetLinkOut(sends_email=mail.sends_email(), valid_minutes=settings.password_reset_minutes)


def send_reset_link(email: str) -> None:
    """Runs after the answer, so a failure can only be logged."""
    settings = get_backend_settings()
    try:
        with session_scope() as db:
            user = db.scalar(select(User).where(User.email == normalise_email(email), User.is_active))
            if user is None:
                log.info("password reset asked for an address without an active account")
                return
            user_id, to, token = user.id, user.email, create_reset_token(user)
        # In the fragment, which browsers never send: the token stays out of access logs and referrers.
        link = f"{settings.public_url.rstrip('/')}/reset-password#token={token}"
        # The display name stays out: whoever registered the address could have put a message in it.
        mail.send(to, "Reset your Sentinel AI password", (
            "Someone asked for a new password for your Sentinel AI account.\n\n"
            f"Choose it here within {settings.password_reset_minutes} minutes:\n{link}\n\n"
            "The link works once. If this was not you, ignore this message: your password stays as it is.\n"
        ))
    except Exception:
        log.exception("the password reset message could not be sent")
        return
    log.info("password reset link created", extra={"user_id": user_id, "by_email": mail.sends_email()})


def reset_password(db: Session, data: PasswordReset) -> TokenOut:
    claims = decode_reset_token(data.token)
    # locked, so that two uses of one link at the same moment cannot both succeed
    user = db.get(User, int(claims["sub"]), with_for_update=True) if claims else None
    if user is None or not user.is_active or not token_matches_user(claims, user):
        raise Invalid(BAD_RESET_LINK)
    user.password_hash = hash_password(data.new_password)
    db.commit()
    log.info("password reset", extra={"user_id": user.id})
    return issue_token(user)


def list_users(db: Session) -> list[User]:
    return list(db.scalars(select(User).order_by(User.id).limit(1000)))


def admin_update_user(db: Session, admin: User, user_id: int, data: UserAdminUpdate) -> User:
    # lock the admins, so that two requests cannot demote the last two administrators at once
    admins = list(db.scalars(select(User).where(User.role == "admin", User.is_active).with_for_update()))
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    role = data.role or user.role
    active = user.is_active if data.is_active is None else data.is_active
    if user in admins and len(admins) == 1 and (role != "admin" or not active):
        raise Conflict("The last active administrator cannot be demoted or disabled")
    user.role, user.is_active = role, active
    db.commit()
    log.info("user updated", extra={"user_id": user.id, "by": admin.id, "role": role, "is_active": active})
    return user


def ensure_admin(db: Session) -> None:
    """Create the configured administrator once. An existing account is never changed."""
    settings = get_settings()
    if db.scalar(select(func.count()).select_from(User).where(User.role == "admin")):
        return
    if not settings.admin_password:
        log.warning("no administrator exists and SENTINEL_ADMIN_PASSWORD is not set; admin features are unreachable")
        return
    email = normalise_email(settings.admin_email)
    if db.scalar(select(User.id).where(User.email == email)):
        log.warning("the configured admin email belongs to an existing non-admin account; it was left unchanged")
        return
    db.add(User(email=email, display_name="Administrator", password_hash=hash_password(settings.admin_password),
                role="admin", is_active=True, preferences={}))
    try:
        db.commit()
    except IntegrityError:  # another API process was faster
        db.rollback()
        return
    log.info("administrator account created")
