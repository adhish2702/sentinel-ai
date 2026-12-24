from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from backend.api.deps import CurrentUser, DbSession
from backend.schemas.api import VideoAnalysisOut
from backend.services import videos
from backend.services.storage import single_file

router = APIRouter(prefix="/videos", tags=["videos"])
media_router = APIRouter(tags=["videos"])

FILE_BODY = {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}}}}}}


@router.post("", status_code=201, openapi_extra=FILE_BODY, summary="Upload a clip and queue its analysis")
async def upload(request: Request, db: DbSession, user: CurrentUser) -> VideoAnalysisOut:
    file = await single_file(request)
    try:
        return await run_in_threadpool(videos.submit, db, user, file.file, file.filename)
    finally:
        await file.close()


@router.post("/sample", status_code=201, summary="Analyse the bundled CC BY clip")
def sample(db: DbSession, user: CurrentUser) -> VideoAnalysisOut:
    return videos.submit_sample(db, user)


@router.get("", summary="Your videos, newest first, without per-frame data")
def list_videos(db: DbSession, user: CurrentUser) -> list[VideoAnalysisOut]:
    return videos.list_videos(db, user)


@router.get("/{job_id}")
def get_video(db: DbSession, user: CurrentUser, job_id: UUID) -> VideoAnalysisOut:
    return videos.to_out(videos.get_video(db, user, job_id))


@router.post("/{job_id}/cancel")
def cancel(db: DbSession, user: CurrentUser, job_id: UUID) -> VideoAnalysisOut:
    return videos.cancel(db, user, job_id)


@router.delete("/{job_id}", status_code=204, summary="Delete the analysis and all its files")
def delete(db: DbSession, user: CurrentUser, job_id: UUID) -> None:
    videos.delete(db, user, job_id)


@media_router.get("/media/{token}", response_class=FileResponse, summary="Signed, expiring file link (Range supported)")
def media(db: DbSession, token: str) -> FileResponse:
    path, media_type = videos.resolve_media(db, token)
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})
