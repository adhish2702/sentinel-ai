"""Download the public source datasets.

Usage: python -m ml_engine.data.download [--only results|events] [--workers 16]

Sources, licences and restrictions are documented in docs/DATASETS.md. Downloads are resumable:
files already present and non-empty are skipped, and every file is written atomically.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

from shared.config import get_settings

log = logging.getLogger("sentinel.download")

STATSBOMB_BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
OPENFOOTBALL_BASE = "https://raw.githubusercontent.com/openfootball/football.json/master"

# (competition_id, season_id): only competitions whose 2015/16 season is complete in the open data.
# Bundesliga 2015/16 is published for 34 of 306 matches, so it is excluded from event analytics.
STATSBOMB_SEASONS = [(2, 27), (11, 27), (12, 27), (7, 27)]

LEAGUES = {"E0": "Premier League", "SP1": "La Liga", "I1": "Serie A", "D1": "Bundesliga", "F1": "Ligue 1"}
OPENFOOTBALL_FILES = {"E0": "en.1", "SP1": "es.1", "I1": "it.1", "D1": "de.1", "F1": "fr.1"}
# First season published by openfootball for each league.
FIRST_SEASON = {"E0": 2010, "D1": 2010, "SP1": 2012, "I1": 2013, "F1": 2014}


def latest_season(today: dt.date | None = None) -> int:
    today = today or dt.date.today()
    return today.year if today.month >= 8 else today.year - 1


def _fetch(client: httpx.Client, url: str, retries: int = 4) -> bytes:
    for attempt in range(retries):
        try:
            response = client.get(url)
            response.raise_for_status()
            return response.content
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status == 404 or attempt == retries - 1:
                raise
            time.sleep(1.5 * 2**attempt)
    raise RuntimeError("unreachable")


def _write_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(payload)
    tmp.replace(path)


def _download_many(jobs: list[tuple[str, Path, bool]], workers: int, refresh: set[Path]) -> dict:
    """jobs: (url, destination, gzip_it)."""
    stats = {"downloaded": 0, "skipped": 0, "failed": []}
    todo = []
    for url, path, gz in jobs:
        if path.exists() and path.stat().st_size > 0 and path not in refresh:
            stats["skipped"] += 1
        else:
            todo.append((url, path, gz))
    limits = httpx.Limits(max_connections=workers)
    with (
        httpx.Client(timeout=60, limits=limits, follow_redirects=True) as client,
        ThreadPoolExecutor(workers) as pool,
    ):
        def run(job: tuple[str, Path, bool]) -> None:
            url, path, gz = job
            body = _fetch(client, url)
            _write_atomic(path, gzip.compress(body, 6) if gz else body)

        futures = {pool.submit(run, job): job for job in todo}
        for i, future in enumerate(as_completed(futures), 1):
            url = futures[future][0]
            try:
                future.result()
                stats["downloaded"] += 1
            except Exception as exc:  # recorded and reported, never swallowed
                stats["failed"].append({"url": url, "error": str(exc)})
                log.warning("failed %s: %s", url, exc)
            if i % 200 == 0:
                log.info("%d/%d files", i, len(todo))
    return stats


def download_results(workers: int = 8) -> dict:
    root, last = get_settings().raw_dir / "openfootball", latest_season()
    jobs = []
    for league, stem in OPENFOOTBALL_FILES.items():
        for year in range(FIRST_SEASON[league], last + 1):
            season = f"{year}-{(year + 1) % 100:02d}"
            jobs.append((f"{OPENFOOTBALL_BASE}/{season}/{stem}.json", root / season / f"{league}.json", False))
    current = {path for _, path, _ in jobs if path.parent.name.startswith(str(last))}
    return _download_many(jobs, workers, refresh=current)


def download_events(workers: int = 16, limit: int | None = None) -> dict:
    root = get_settings().events_dir
    index = [(f"{STATSBOMB_BASE}/competitions.json", root / "competitions.json", False)]
    index += [
        (f"{STATSBOMB_BASE}/matches/{c}/{s}.json", root / "matches" / f"{c}_{s}.json", False)
        for c, s in STATSBOMB_SEASONS
    ]
    first = _download_many(index, workers, refresh=set())
    if first["failed"]:
        return first
    jobs = []
    for c, s in STATSBOMB_SEASONS:
        matches = json.loads((root / "matches" / f"{c}_{s}.json").read_text(encoding="utf-8"))
        for match in matches[:limit]:
            mid = match["match_id"]
            jobs.append((f"{STATSBOMB_BASE}/events/{mid}.json", root / "events" / f"{mid}.json.gz", True))
            jobs.append((f"{STATSBOMB_BASE}/lineups/{mid}.json", root / "lineups" / f"{mid}.json.gz", True))
    return _download_many(jobs, workers, refresh=set())


def _digest(path: Path) -> dict:
    body = path.read_bytes()
    # hash gzip members on their content: gzip headers embed a timestamp
    content = gzip.decompress(body) if path.suffix == ".gz" else body
    return {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}


def write_manifest(workers: int = 6) -> Path:
    """SHA-256 manifest of all raw files so that a dataset version can be verified later."""
    settings = get_settings()
    entries = {}
    with ThreadPoolExecutor(workers) as pool:  # zlib and hashlib release the GIL
        for label, base in (("openfootball", settings.raw_dir / "openfootball"), ("statsbomb", settings.events_dir)):
            paths = sorted(p for p in base.rglob("*") if p.is_file() and p.suffix != ".part")
            names = [f"{label}/{p.relative_to(base).as_posix()}" for p in paths]
            entries.update(zip(names, pool.map(_digest, paths), strict=True))
    out = settings.raw_dir / "manifest.json"
    out.write_text(json.dumps({"generated_at": dt.datetime.now(dt.UTC).isoformat(), "files": entries}, indent=1))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["results", "events"])
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--limit", type=int, help="max event matches per competition (development)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    get_settings().ensure_dirs()
    failed = 0
    if args.only != "events":
        stats = download_results(min(args.workers, 8))
        log.info("results: %s", stats)
        failed += len(stats["failed"])
    if args.only != "results":
        stats = download_events(args.workers, args.limit)
        log.info("events: %s", stats)
        failed += len(stats["failed"])
    log.info("manifest: %s", write_manifest())
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
