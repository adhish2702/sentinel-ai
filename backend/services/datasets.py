"""Dataset inspector: upload, validation, profile and ingestion of match-result CSV files."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import BinaryIO

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.errors import Conflict, Invalid, NotFound, UnsupportedType
from backend.core.jsonsafe import json_safe
from backend.services import jobs
from backend.services.storage import CHUNK, dataset_path, display_name, save_stream
from ml_engine.data.results import REQUIRED, clean_results, profile_frame, read_results_csv
from shared.config import get_settings
from shared.db.models import Dataset, Job, User

log = logging.getLogger("sentinel.datasets")
MAX_ROWS = 500_000
MAX_COLUMNS = 400
BINARY_MAGIC = (b"PAR1", b"PK\x03\x04", b"\x80\x04", b"\x80\x05", b"\x1f\x8b", b"%PDF", b"\xd0\xcf\x11\xe0", b"SQLite")


def ensure_text(path: Path) -> None:
    """Accept text only. Parquet, pickles, archives and spreadsheets are refused by content."""
    with path.open("rb") as handle:
        head = handle.read(8)
        if head.startswith(BINARY_MAGIC):
            raise UnsupportedType("Only CSV text files are accepted")
        handle.seek(0)
        while chunk := handle.read(CHUNK):
            if b"\x00" in chunk:
                raise UnsupportedType("Only CSV text files are accepted")


def parse_csv(path: Path) -> pd.DataFrame:
    try:
        frame = read_results_csv(path)
    except (ValueError, pd.errors.ParserError) as exc:  # EmptyDataError is a ValueError
        raise Invalid("The file could not be read as CSV") from exc
    if frame.empty or len(frame.columns) < 2:
        raise Invalid("The file has no table: at least two comma separated columns and one row are needed")
    if len(frame) > MAX_ROWS or len(frame.columns) > MAX_COLUMNS:
        raise Invalid(f"The table is too large: at most {MAX_ROWS:,} rows and {MAX_COLUMNS} columns are accepted")
    return frame


def inspect(frame: pd.DataFrame) -> tuple[str, str, dict]:
    """(kind, status, profile). Files that look like match results are checked with the same rules
    as the bulk ingestion; anything else can be inspected but not ingested."""
    profile = profile_frame(frame)
    columns = {str(c).strip() for c in frame.columns}
    if len(columns & REQUIRED.keys()) < 4:
        profile["issues"] = [{"severity": "info", "rows": 0, "message":
                              f"Not a match results file (it needs {', '.join(REQUIRED)}), so it cannot be ingested"}]
        return "other", "validated", json_safe(profile)
    _, report = clean_results(frame)
    profile |= {"issues": report.issues, "rows_valid": report.rows_out, "duplicate_fixtures": report.duplicates}
    return "match_results", "validated" if report.ok else "invalid", json_safe(profile)


def upload(db: Session, user: User, stream: BinaryIO, filename: str | None) -> Dataset:
    stored = f"{uuid.uuid4().hex}.csv"
    path = dataset_path(stored)
    user_id = user.id
    db.commit()  # hand the connection back while the file is copied and profiled
    size, sha256 = save_stream(stream, path, get_settings().max_dataset_upload_mb * 1024 * 1024)
    try:
        existing = db.scalar(select(Dataset.id).where(Dataset.sha256 == sha256, Dataset.origin == "upload"))
        if existing:
            raise Conflict(f"The same file was already uploaded as dataset {existing}")
        db.commit()
        ensure_text(path)
        frame = parse_csv(path)
        kind, status, profile = inspect(frame)
        row = Dataset(name=display_name(filename, "Uploaded dataset"), kind=kind, origin="upload", stored_path=stored,
                      sha256=sha256, size_bytes=size, row_count=len(frame), profile=profile, status=status,
                      uploaded_by=user_id)
        db.add(row)
        db.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    log.info("dataset uploaded", extra={"dataset_id": row.id, "kind": kind, "status": status, "rows": len(frame)})
    return row


def get_dataset(db: Session, dataset_id: int) -> Dataset:
    row = db.get(Dataset, dataset_id)
    if row is None:
        raise NotFound("Dataset not found")
    return row


def list_datasets(db: Session) -> list[Dataset]:
    return list(db.scalars(select(Dataset).order_by(Dataset.id.desc()).limit(500)))


def start_ingestion(db: Session, user: User, dataset_id: int) -> Job:
    row = get_dataset(db, dataset_id)
    if row.origin != "upload":
        raise Conflict("Built-in datasets are loaded with: python -m ml_engine.data.ingest")
    if row.kind != "match_results":
        raise Invalid("Only match results can be ingested")
    if row.status == "invalid":
        raise Invalid("The dataset has validation errors. Fix the file and upload it again.")
    return jobs.create_job(db, kind="ingestion", title=f"Ingest {row.name}", payload={"dataset_id": row.id},
                           user_id=user.id, exclusive="ingestion")


def delete_dataset(db: Session, dataset_id: int) -> None:
    row = get_dataset(db, dataset_id)
    if row.origin != "upload":
        raise Conflict("Built-in datasets cannot be deleted")
    active = db.scalar(select(Job.id).where(
        Job.kind == "ingestion", Job.status.in_(jobs.ACTIVE), Job.payload["dataset_id"].as_integer() == dataset_id))
    if active:
        raise Conflict("The dataset is being ingested")
    path = dataset_path(row.stored_path or "")
    db.delete(row)
    db.commit()
    if path is not None:
        path.unlink(missing_ok=True)
