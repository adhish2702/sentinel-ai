"""Back up the SENTINEL AI database with pg_dump.

Usage: python scripts/backup_db.py [--out DIR]

Writes a compressed custom-format dump to SENTINEL_RUNTIME_DIR/backups and checks that it can be
read. The dump contains user accounts (e-mail addresses and password hashes): store it privately.
Restoring is described in docs/DEPLOYMENT.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
import subprocess
from pathlib import Path

from pg_tools import connection_args, database_url, find_binary, get_settings, password_env


def backup(folder: Path) -> Path:
    url = database_url()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{url.database}-{dt.datetime.now():%Y%m%d-%H%M%S}.dump"
    partial = target.with_suffix(".part")
    command = [find_binary("pg_dump"), *connection_args(url), "--format=custom", "--no-owner", "--no-privileges",
               "--file", str(partial), url.database]
    result = subprocess.run(command, env=password_env(url), capture_output=True, text=True)
    if result.returncode:
        partial.unlink(missing_ok=True)
        raise SystemExit(f"pg_dump failed: {result.stderr.strip()}")
    listing = subprocess.run([find_binary("pg_restore"), "--list", str(partial)], capture_output=True, text=True)
    tables = listing.stdout.count(" TABLE DATA ")
    if listing.returncode or not tables:
        raise SystemExit(f"The dump at {partial} cannot be read: {listing.stderr.strip() or 'it has no tables'}")
    partial.replace(target)
    print(f"{target}  {target.stat().st_size / 1e6:.1f} MB, {tables} tables")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=get_settings().runtime_dir / "backups")
    backup(parser.parse_args().out)
