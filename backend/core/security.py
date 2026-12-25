"""Password hashing, access tokens and signed media links."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import time
from dataclasses import dataclass

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from backend.core.config import get_backend_settings
from backend.core.errors import Unauthorized
from shared.config import get_settings
from shared.db.models import User

ALGORITHM = "HS256"
_hasher = PasswordHasher()  # argon2id with the library's current recommended cost
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored: str | None) -> bool:
    """Always does one full argon2 verification, so an unknown email costs as much as a known one."""
    try:
        matches = _hasher.verify(stored or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and stored is not None


def needs_rehash(stored: str) -> bool:
    return _hasher.check_needs_rehash(stored)


def _key(purpose: str) -> bytes:
    """One derived key per purpose: a media link can never be replayed as an access token."""
    return hmac.new(get_settings().jwt_secret.encode(), f"sentinel:{purpose}".encode(), hashlib.sha256).digest()


def _credential_stamp(user: User) -> str:
    """Changes with the password, which signs out every session issued before the change."""
    return hmac.new(_key("stamp"), user.password_hash.encode(), hashlib.sha256).hexdigest()[:16]


def create_access_token(user: User) -> tuple[str, int]:
    lifetime = dt.timedelta(minutes=get_settings().jwt_expire_minutes)
    now = dt.datetime.now(dt.UTC)
    claims = {"sub": str(user.id), "iat": now, "exp": now + lifetime, "stamp": _credential_stamp(user)}
    return jwt.encode(claims, _key("access"), algorithm=ALGORITHM), int(lifetime.total_seconds())


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(
            token, _key("access"), algorithms=[ALGORITHM], options={"require": ["sub", "iat", "exp", "stamp"]}
        )
    except jwt.ExpiredSignatureError as exc:
        raise Unauthorized("Your session has expired. Sign in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise Unauthorized("Invalid access token") from exc


def token_matches_user(claims: dict, user: User) -> bool:
    return hmac.compare_digest(str(claims["stamp"]), _credential_stamp(user))


# ---------------------------------------------------------------------------- password reset ---
def create_reset_token(user: User) -> str:
    """Works once: it carries the stamp of the current password, which the reset itself changes."""
    expires = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=get_backend_settings().password_reset_minutes)
    claims = {"sub": str(user.id), "exp": expires, "stamp": _credential_stamp(user)}
    return jwt.encode(claims, _key("reset"), algorithm=ALGORITHM)


def decode_reset_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, _key("reset"), algorithms=[ALGORITHM], options={"require": ["sub", "exp", "stamp"]})
    except jwt.InvalidTokenError:
        return None


# ------------------------------------------------------------------------------- media links ---
@dataclass(frozen=True)
class MediaClaim:
    job_id: str
    file: str


def create_media_token(job_id: str, file: str) -> str:
    """Token bound to one job and one file key.

    The expiry is rounded up to a window so that polling the job returns the same URL; a new URL on
    every poll would make a playing <video> element reload.
    """
    window = get_backend_settings().media_token_minutes * 60
    expires = (int(time.time()) // window + 2) * window
    return jwt.encode({"job": job_id, "file": file, "exp": expires}, _key("media"), algorithm=ALGORITHM)


def decode_media_token(token: str) -> MediaClaim | None:
    try:
        claims = jwt.decode(token, _key("media"), algorithms=[ALGORITHM], options={"require": ["job", "file", "exp"]})
    except jwt.InvalidTokenError:
        return None
    return MediaClaim(str(claims["job"]), str(claims["file"]))
