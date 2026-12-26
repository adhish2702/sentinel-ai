"""Backend-only settings. Everything shared with the engines lives in ``shared.config``."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

import email_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from shared.config import REPO_ROOT, get_settings
from shared.network import lan_address

API_PREFIX = "/api/v1"
APP_VERSION = "0.1.0"
# The pages inside the Android app come from here (server.androidScheme in frontend/capacitor.config.ts).
PHONE_APP_ORIGIN = "http://localhost"
MIN_SECRET_LENGTH = 32


class BackendSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_prefix="SENTINEL_", extra="ignore", case_sensitive=False
    )

    # Start one worker subprocess together with the API. Convenient in development only.
    embedded_worker: bool = False
    worker_poll_seconds: float = 1.0
    # Import the prediction engines in the background after startup, so that no user waits for it.
    warm_engines: bool = True

    media_token_minutes: int = 60
    # Everything except the upload routes, which have their own limits in shared.config.
    max_body_kb: int = 512
    max_active_videos_per_user: int = 3

    cache_ttl_seconds: int = 300

    # In-memory limits, per API process.
    login_failures_per_account: int = 8
    login_attempts_per_ip: int = 60
    login_window_seconds: int = 300
    registrations_per_ip_per_hour: int = 30
    analyst_messages_per_minute: int = 20
    password_resets_per_account_per_hour: int = 5
    password_resets_per_ip_per_hour: int = 30

    # Where people open the app: the start of links in mails and the address shown for phones. The Host
    # header of a request is never used, because whoever asks for a reset could choose it. "{lan}" stands for
    # the address of this computer in its home network, whatever that is at the moment.
    public_url: str = "http://localhost:5173"
    password_reset_minutes: int = 30

    # Without a host, mails are saved as files instead (see backend.core.mail).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""  # default: smtp_username

    # Threads that run the plain ``def`` routes, and requests that may use the database at once. Kept
    # below pool_size + max_overflow (20) of the database pool so that nobody queues for a connection.
    request_threads: int = 16

    def web_address(self) -> str:
        """``public_url`` as it is right now, without a slash at the end."""
        address = self.public_url.rstrip("/")
        return address.replace("{lan}", lan_address() or "localhost") if "{lan}" in address else address


@lru_cache
def get_backend_settings() -> BackendSettings:
    return BackendSettings()


def validate_startup_settings() -> None:
    """Refuse to run with settings that would make authentication worthless."""
    settings = get_settings()
    if len(settings.jwt_secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"SENTINEL_JWT_SECRET must have at least {MIN_SECRET_LENGTH} characters. Generate one with: "
            'python -c "import secrets; print(secrets.token_urlsafe(48))"'
        )
    backend = get_backend_settings()
    if backend.smtp_host and not (backend.smtp_from or backend.smtp_username):
        raise RuntimeError("SENTINEL_SMTP_HOST is set, so SENTINEL_SMTP_FROM needs the sender address")
    allow_reserved_admin_domain(settings.admin_email)


def allow_reserved_admin_domain(admin_email: str) -> None:
    """Accept the reserved name of the configured admin address, such as ``admin@sentinel.local``.

    ``EmailStr`` rejects reserved names like ``.local``, so the default admin could never log in.
    email-validator documents editing this list for exactly that purpose.
    """
    domain = admin_email.rpartition("@")[2].lower()
    reserved = email_validator.SPECIAL_USE_DOMAIN_NAMES
    for name in [n for n in reserved if domain == n or domain.endswith(f".{n}")]:
        reserved.remove(name)
