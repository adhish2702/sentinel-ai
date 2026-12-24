"""Files under ``settings.storage_dir``. Names always come from the server, never from a client."""

from __future__ import annotations

import hashlib
import logging
import shutil
import unicodedata
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from fastapi import Request
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from backend.core.errors import Invalid, TooLarge
from shared.config import get_settings

log = logging.getLogger("sentinel.storage")
CHUNK = 1024 * 1024


def video_dir(job_id: UUID | str) -> Path:
    # going through UUID guarantees that the id cannot contain a path separator
    return get_settings().storage_dir / "videos" / str(UUID(str(job_id)))


def dataset_path(stored: str) -> Path | None:
    """Location of an uploaded dataset, or None when the stored value points anywhere else."""
    root = (get_settings().storage_dir / "datasets").resolve()
    path = (root / stored).resolve()
    return path if path.parent == root else None


def display_name(filename: str | None, fallback: str) -> str:
    """The client's file name for display only: last path part, printable characters, bounded."""
    name = (filename or "").replace("\\", "/").rpartition("/")[2]
    name = "".join(ch for ch in unicodedata.normalize("NFC", name) if ch.isprintable()).strip()
    return name[:120] or fallback


async def single_file(request: Request) -> UploadFile:
    """Read the multipart form. Called inside the route, after authentication, on purpose: with a
    ``File`` parameter FastAPI would receive the whole body before checking who sent it."""
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise HTTPException(415, "Send the file as multipart/form-data in a field named 'file'")
    form = await request.form(max_files=1, max_fields=5)
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise Invalid("Attach a file in the field 'file'")
    return upload


def save_stream(source: BinaryIO, target: Path, max_bytes: int) -> tuple[int, str]:
    """Copy to disk in chunks and return (size, sha256). Nothing is left behind on failure."""
    target.parent.mkdir(parents=True, exist_ok=True)
    digest, size = hashlib.sha256(), 0
    try:
        with target.open("xb") as out:
            while chunk := source.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise TooLarge(f"The file is larger than the limit of {max_bytes // CHUNK} MB")
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise Invalid("The file is empty")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return size, digest.hexdigest()


def remove_tree(path: Path) -> None:
    """Best effort: on Windows a file that is still being streamed cannot be deleted."""
    def report(_function, name, error) -> None:
        log.warning("could not delete a file", extra={"file": str(name), "error": type(error).__name__})

    if path.exists():
        shutil.rmtree(path, onexc=report)
