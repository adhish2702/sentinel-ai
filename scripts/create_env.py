"""Create .env from .env.example with generated secrets. Standard library only; never prints a secret.

Usage: python scripts/create_env.py [--runtime-dir DIR]

An existing .env is never changed. Used by setup.ps1 and setup.sh.
"""

from __future__ import annotations

import argparse
import os
import re
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render(example: str, runtime_dir: Path) -> str:
    """Fill the example. URL-safe tokens need no quoting in the file or in the database URL."""
    database_password = secrets.token_urlsafe(24)
    values = {
        "SENTINEL_RUNTIME_DIR": runtime_dir.as_posix(),
        # 5433: the project cluster that `python scripts/dev.py db init` creates
        "SENTINEL_DATABASE_URL": f"postgresql+psycopg://sentinel:{database_password}@localhost:5433/sentinel",
        "SENTINEL_JWT_SECRET": secrets.token_urlsafe(48),
        "SENTINEL_ADMIN_PASSWORD": secrets.token_urlsafe(18),
        "POSTGRES_PASSWORD": database_password,  # docker-compose.yml
    }
    for key, value in values.items():
        line = f"{key}={value}"
        example, found = re.subn(rf"^{key}=.*$", lambda _, line=line: line, example, flags=re.MULTILINE)
        if not found:
            example = f"{example.rstrip()}\n\n# Password of the Docker Compose database\n{line}\n"
    return example


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runtime-dir", type=Path, default=Path.home() / ".sentinel-ai")
    args = parser.parse_args()
    target = ROOT / ".env"
    try:
        # "x" makes the check and the creation one step, so an existing file is never overwritten
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(".env already exists and was left unchanged")
        return
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
        file.write(render((ROOT / ".env.example").read_text(encoding="utf-8"), args.runtime_dir))
    print("Created .env with generated secrets. The admin login is in that file; keep it private.")


if __name__ == "__main__":
    main()
