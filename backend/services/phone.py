"""How a phone gets to this server, and the Android app that ``scripts/build_app.py`` made for it."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from urllib.parse import urlsplit

from backend.core.config import get_backend_settings
from backend.core.errors import NotFound
from backend.schemas.api import AndroidAppOut, PhoneAccessOut
from shared.config import get_settings

THIS_COMPUTER_ONLY = {"localhost", "127.0.0.1", "::1"}


def android_file() -> Path:
    return get_settings().runtime_dir / "app" / "sentinel-ai.apk"


def access() -> PhoneAccessOut:
    address = get_backend_settings().web_address()
    reachable = urlsplit(address).hostname not in THIS_COMPUTER_ONLY
    file = android_file()
    app = None
    if file.is_file():
        info = file.stat()
        app = AndroidAppOut(size_bytes=info.st_size, built_at=dt.datetime.fromtimestamp(info.st_mtime, dt.UTC))
    return PhoneAccessOut(address=address if reachable else None, android_app=app)


def require_android_file() -> Path:
    file = android_file()
    if not file.is_file():
        raise NotFound("The Android app has not been built on this server.")
    return file
