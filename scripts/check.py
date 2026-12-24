"""Run every fast check at the same time and print one summary.

Usage: python scripts/check.py [--only ruff,pytest,eslint,types,vitest] [--verbose]

The Python tests need the database behind SENTINEL_DATABASE_URL (``python scripts/dev.py db start``).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NPM = shutil.which("npm") or "npm"
PYTHON = [sys.executable, "-m"]
CHECKS = {
    "ruff": [*PYTHON, "ruff", "check", "."],
    "pytest": [*PYTHON, "pytest", "-m", "not slow"],
    "eslint": [NPM, "--prefix", "frontend", "run", "lint"],
    "types": [NPM, "--prefix", "frontend", "run", "typecheck"],
    "vitest": [NPM, "--prefix", "frontend", "run", "test"],
}


def run(name: str) -> tuple[str, bool, float, str]:
    started = time.perf_counter()
    env = {**os.environ, "PYTHONUTF8": "1", "NO_COLOR": "1"}
    try:
        result = subprocess.run(CHECKS[name], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                                errors="replace")
        ok, output = result.returncode == 0, result.stdout + result.stderr
    except FileNotFoundError as exc:
        ok, output = False, f"{exc}. Is Node.js installed?"
    return name, ok, time.perf_counter() - started, output.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", default=",".join(CHECKS), help="comma-separated subset")
    parser.add_argument("--verbose", action="store_true", help="also show the output of checks that passed")
    args = parser.parse_args()
    names = args.only.split(",")
    unknown = set(names) - CHECKS.keys()
    if unknown:
        parser.error(f"unknown checks: {', '.join(sorted(unknown))}")
    with ThreadPoolExecutor(len(names)) as pool:
        results = list(pool.map(run, names))
    for name, ok, _, output in results:
        if output and (args.verbose or not ok):
            print(f"\n--- {name} " + "-" * (70 - len(name)) + f"\n{output}")
    print()
    for name, ok, seconds, output in results:
        last = output.splitlines()[-1] if output else ""
        print(f"{'pass' if ok else 'FAIL'}  {name:<8} {seconds:6.1f} s  {last[:90]}")
    return 0 if all(ok for _, ok, _, _ in results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
