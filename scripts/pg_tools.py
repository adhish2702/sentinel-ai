"""PostgreSQL helpers shared by dev.py and backup_db.py. Passwords travel in the environment only."""

from __future__ import annotations

import os
import re
import shutil
import socket
import sys
from pathlib import Path

from sqlalchemy.engine import URL, make_url

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared.config import get_settings

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _version(path: Path) -> int:
    match = re.search(r"postgresql[@\\/-]*(\d+)", str(path), re.IGNORECASE)
    return int(match[1]) if match else 0


def find_binary(name: str) -> str:
    """Look in PG_BIN, then the usual install folders (newest first), then PATH."""
    exe = f"{name}.exe" if os.name == "nt" else name
    if os.environ.get("PG_BIN"):
        found = shutil.which(exe, path=os.environ["PG_BIN"])
        if found:
            return found
        raise SystemExit(f"{exe} was not found in PG_BIN ({os.environ['PG_BIN']})")
    folders = [Path(r"C:\Program Files\PostgreSQL").glob("*/bin")] if os.name == "nt" else [
        Path("/usr/lib/postgresql").glob("*/bin"), Path("/opt/homebrew/opt").glob("postgresql@*/bin"),
        Path("/usr/local/opt").glob("postgresql@*/bin")]
    for folder in sorted((p for group in folders for p in group), key=_version, reverse=True):
        if (folder / exe).exists():
            return str(folder / exe)
    found = shutil.which(exe)
    if found:
        return found
    raise SystemExit(f"{exe} was not found. Install PostgreSQL 17 or set PG_BIN to its bin folder.")


def database_url() -> URL:
    return make_url(get_settings().database_url)


def connection_args(url: URL) -> list[str]:
    return ["--host", url.host or "localhost", "--port", str(url.port or 5432), "--username", url.username or ""]


def password_env(url: URL) -> dict[str, str]:
    return {**os.environ, "PGPASSWORD": url.password or ""}


def port_open(port: int, host: str = "localhost") -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False
