"""Video uploads, their analysis jobs and the signed links to their files."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.orm import Session

from backend.core.config import API_PREFIX, get_backend_settings
from backend.core.engines import engine
from backend.core.errors import Conflict, Invalid, NotFound, UnsupportedType
from backend.core.security import create_media_token, decode_media_token
from backend.schemas.api import JobOut, VideoAnalysisOut, VideoMedia
from backend.services import jobs
from backend.services.storage import display_name, remove_tree, save_stream, video_dir
from shared.config import REPO_ROOT, get_settings
from shared.db.models import Job, User

log = logging.getLogger("sentinel.videos")
SAMPLE_CLIP = REPO_ROOT / "data" / "sample" / "match_clip.mp4"
MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".avi": "video/x-msvideo", ".mkv": "video/x-matroska",
               ".webm": "video/webm", ".jpg": "image/jpeg", ".png": "image/png"}


def container_suffix(head: bytes) -> str | None:
    """File extension from the magic bytes. The client's name and MIME type are not evidence."""
    if head[4:8] == b"ftyp":
        return ".mov" if head[8:12] == b"qt  " else ".mp4"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return ".avi"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return ".webm" if b"webm" in head else ".mkv"
    return None


def submit(db: Session, user: User, stream: BinaryIO, filename: str | None) -> VideoAnalysisOut:
    if jobs.count_active(db, user.id, "video") >= get_backend_settings().max_active_videos_per_user:
        raise Conflict("You already have several videos in progress. Wait for one to finish or cancel it.")
    suffix = container_suffix(stream.read(64))
    stream.seek(0)
    if suffix is None:
        raise UnsupportedType("Upload a video file: MP4, MOV, AVI, MKV or WebM")
    user_id = user.id
    db.commit()  # hand the connection back during the copy
    job_id, title = uuid.uuid4(), display_name(filename, "Video")
    folder = video_dir(job_id)
    source = folder / f"source{suffix}"
    try:
        save_stream(stream, source, get_settings().max_video_upload_mb * 1024 * 1024)
        try:
            info = engine("computer_vision.pipeline", "probe_video")(source)
        except ValueError as exc:
            raise Invalid(f"The video cannot be read: {exc}") from exc
        job = jobs.create_job(db, kind="video", title=title, user_id=user_id, job_id=job_id,
                              payload={"source": source.name, "video": info})
    except BaseException:
        remove_tree(folder)
        raise
    return to_out(job)


def submit_sample(db: Session, user: User) -> VideoAnalysisOut:
    if not SAMPLE_CLIP.exists():
        raise NotFound("The sample clip is not installed on this server")
    with SAMPLE_CLIP.open("rb") as stream:
        return submit(db, user, stream, "Sample match clip")


def list_videos(db: Session, user: User) -> list[VideoAnalysisOut]:
    return [to_out(job) for job in jobs.list_jobs(db, user, kind="video", limit=50)]


def get_video(db: Session, user: User, job_id: uuid.UUID) -> Job:
    return jobs.get_job(db, user, job_id, kind="video", admin_access=False)


def cancel(db: Session, user: User, job_id: uuid.UUID) -> VideoAnalysisOut:
    return to_out(jobs.cancel_job(db, get_video(db, user, job_id)))


def delete(db: Session, user: User, job_id: uuid.UUID) -> None:
    job = get_video(db, user, job_id)
    if job.status == "running":
        raise Conflict("The analysis is running. Cancel it before deleting the video.")
    db.delete(job)
    db.commit()
    remove_tree(video_dir(job_id))


# -------------------------------------------------------------------------------- media ---
def media_path(job_id: uuid.UUID | str, file: str) -> Path | None:
    """File behind a media key. Keys map to fixed names, so no token can name another path."""
    folder = video_dir(job_id)
    # the encoder decides between annotated.mp4 and annotated.webm
    pattern = {"source": "source.*", "annotated": "output/annotated.*", "thumbnail": "output/thumbnail.jpg"}.get(file)
    return next((p for p in sorted(folder.glob(pattern)) if p.is_file()), None) if pattern else None


def to_out(job: Job | JobOut) -> VideoAnalysisOut:
    def url(file: str) -> str | None:
        ready = media_path(job.id, file) is not None
        return f"{API_PREFIX}/media/{create_media_token(str(job.id), file)}" if ready else None

    done = job.status == "succeeded"
    return VideoAnalysisOut(job=JobOut.model_validate(job), media=VideoMedia(
        annotated_video_url=url("annotated") if done else None, thumbnail_url=url("thumbnail") if done else None,
        source_video_url=url("source")))


def resolve_media(db: Session, token: str) -> tuple[Path, str]:
    claim = decode_media_token(token)
    if claim is None:
        raise NotFound("This link is invalid or has expired")
    try:
        job = db.get(Job, uuid.UUID(claim.job_id))
    except ValueError:
        raise NotFound("This link is invalid or has expired") from None
    path = media_path(job.id, claim.file) if job is not None else None
    if path is None:
        raise NotFound("The file no longer exists")
    return path, MEDIA_TYPES.get(path.suffix, "application/octet-stream")
