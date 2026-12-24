"""Upload abuse, signed media and dataset handling."""

from __future__ import annotations

import datetime as dt
import uuid
from pathlib import Path

import jwt
import numpy as np
import pytest

from backend.core import security
from backend.services.storage import video_dir
from shared.config import get_settings
from shared.db import session_scope
from shared.db.models import Job
from tests.integration.seed import ARSENAL

API = "/api/v1"
HEADER = "Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR\n"
GOOD_CSV = HEADER + "E0,26/09/2015,Arsenal,Derby,2,1,H\nE0,26/09/2015,Chelsea,Brighton,0,0,D\n"


def files_under(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


@pytest.fixture(scope="session")
def clip(tmp_path_factory) -> bytes:
    """One second of real video, small enough to post many times."""
    cv2 = pytest.importorskip("cv2")
    path = tmp_path_factory.mktemp("clip") / "clip.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for n in range(10):
        writer.write(np.full((240, 320, 3), n * 20, dtype=np.uint8))
    writer.release()
    return path.read_bytes()


@pytest.fixture
def send(client, auth_headers):
    def post(path: str, name: str, content: bytes | str, *, headers=None, mime="application/octet-stream"):
        body = content.encode() if isinstance(content, str) else content
        return client.post(API + path, headers=headers or auth_headers, files={"file": (name, body, mime)})

    return post


# -------------------------------------------------------------------------------- videos ---
def test_video_upload_queues_a_job(send, clip, isolated_storage):
    answer = send("/videos", "derby day.mp4", clip)
    assert answer.status_code == 201, answer.text
    job = answer.json()["job"]
    assert (job["kind"], job["status"], job["title"]) == ("video", "queued", "derby day.mp4")
    media = answer.json()["media"]
    assert media["source_video_url"].startswith(f"{API}/media/")
    assert media["annotated_video_url"] is None and media["thumbnail_url"] is None
    assert [p.name for p in files_under(isolated_storage)] == ["source.mp4"]


@pytest.mark.parametrize("name", ["../../../evil.mp4", "..\\..\\evil.mp4", "C:\\Windows\\evil.mp4", "/etc/evil.mp4",
                                  "evil.mp4\x00.exe", "con.mp4", "a" * 400 + ".mp4", ""])
def test_the_client_file_name_never_reaches_the_disk(send, clip, isolated_storage, name):
    answer = send("/videos", name or "x", clip)
    assert answer.status_code == 201, answer.text
    title = answer.json()["job"]["title"]
    assert "/" not in title and "\\" not in title and "\x00" not in title and len(title) <= 120
    folder = video_dir(answer.json()["job"]["id"])
    assert files_under(isolated_storage.parent) == [folder / "source.mp4"]


@pytest.mark.parametrize(("name", "content", "status"), [
    ("clip.mp4", b"MZ\x90\x00" + b"\x00" * 500, 415),  # a program with a video name
    ("clip.mp4", b"<html><script>alert(1)</script></html>", 415),
    ("clip.mp4", b"", 415),
    ("clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 4000, 422),  # right signature, no video inside
])
def test_bad_videos_leave_nothing_behind(send, client, auth_headers, isolated_storage, name, content, status):
    answer = send("/videos", name, content, mime="video/mp4")
    assert answer.status_code == status, answer.text
    assert files_under(isolated_storage) == []
    assert client.get(f"{API}/videos", headers=auth_headers).json() == []


def test_truncated_video_is_rejected(send, clip, isolated_storage):
    assert send("/videos", "clip.mp4", clip[: len(clip) // 3]).status_code == 422
    assert files_under(isolated_storage) == []


def test_oversized_video_is_rejected_and_removed(send, clip, isolated_storage, monkeypatch):
    # below the body limit of the middleware, so the check while copying is what is tested
    monkeypatch.setattr(get_settings(), "max_video_upload_mb", 0)
    answer = send("/videos", "clip.mp4", clip)
    assert answer.status_code == 413
    assert "detail" in answer.json()
    assert files_under(isolated_storage) == []


def test_ordinary_requests_have_a_small_body_limit(client):
    answer = client.post(f"{API}/auth/login", content=b"x" * (600 * 1024), headers={"Content-Type": "application/json"})
    assert answer.status_code == 413


def test_upload_needs_a_file_field(client, auth_headers):
    assert client.post(f"{API}/videos", headers=auth_headers, json={}).status_code == 415
    assert client.post(f"{API}/videos", headers=auth_headers, files={"other": ("a.mp4", b"x")}).status_code == 422
    assert client.post(f"{API}/videos", headers=auth_headers, files={"file": (None, "text")}).status_code == 422


def test_uploads_are_refused_before_the_body_is_parsed(client, clip):
    assert client.post(f"{API}/videos", files={"file": ("a.mp4", clip)}).status_code == 401


def test_a_user_cannot_fill_the_queue(send, clip):
    codes = [send("/videos", "clip.mp4", clip).status_code for _ in range(4)]
    assert codes == [201, 201, 201, 409]


def test_cancel_and_delete(send, client, auth_headers, clip, isolated_storage):
    url = f"{API}/videos/{send('/videos', 'clip.mp4', clip).json()['job']['id']}"
    assert client.post(f"{url}/cancel", headers=auth_headers).json()["job"]["status"] == "cancelled"
    assert client.post(f"{url}/cancel", headers=auth_headers).status_code == 409
    assert client.delete(url, headers=auth_headers).status_code == 204
    assert client.get(url, headers=auth_headers).status_code == 404
    assert files_under(isolated_storage) == []


def test_a_running_video_must_be_cancelled_first(send, client, auth_headers, clip):
    job_id = send("/videos", "clip.mp4", clip).json()["job"]["id"]
    with session_scope() as session:
        session.get(Job, uuid.UUID(job_id)).status = "running"
    assert client.delete(f"{API}/videos/{job_id}", headers=auth_headers).status_code == 409


# --------------------------------------------------------------------------------- media ---
@pytest.fixture
def media(send, clip) -> tuple[str, str]:
    body = send("/videos", "clip.mp4", clip).json()
    return body["job"]["id"], body["media"]["source_video_url"]


def test_media_supports_ranges_without_a_login(client, clip, media):
    _, url = media
    whole = client.get(url)
    assert (whole.status_code, whole.content) == (200, clip)
    assert whole.headers["content-type"] == "video/mp4"
    assert whole.headers["accept-ranges"] == "bytes"
    part = client.get(url, headers={"Range": "bytes=10-19"})
    assert (part.status_code, part.content) == (206, clip[10:20])
    assert part.headers["content-range"] == f"bytes 10-19/{len(clip)}"
    tail = client.get(url, headers={"Range": "bytes=-5"})
    assert (tail.status_code, tail.content) == (206, clip[-5:])
    assert client.get(url, headers={"Range": f"bytes={len(clip) + 10}-"}).status_code == 416


def test_media_links_expire(client, media, monkeypatch):
    job_id, _ = media
    now = dt.datetime.now(dt.UTC)
    expired = jwt.encode({"job": job_id, "file": "source", "exp": now - dt.timedelta(seconds=5)},
                         security._key("media"), algorithm="HS256")
    assert client.get(f"{API}/media/{expired}").status_code == 404


def test_forged_media_links(client, media, analyst):
    job_id, url = media
    token = url.rsplit("/", 1)[1]
    exp = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)

    def sign(key=None, **claims):
        return jwt.encode({"job": job_id, "file": "source", "exp": exp, **claims},
                          key or security._key("media"), algorithm="HS256")

    assert client.get(f"{API}/media/{sign()}").status_code == 200  # the forgery helper itself is right
    access, _ = security.create_access_token(analyst)
    for bad in (sign(file="../source.mp4"), sign(file="source.mp4"), sign(job="../../etc"), sign(job=str(uuid.uuid4())),
                sign(key="k" * 40), sign(file="annotated"), access, token[:-3] + "abc", "x", "..%2f..%2f.env"):
        assert client.get(f"{API}/media/{bad}").status_code == 404, bad


def test_media_token_is_not_an_access_token(client, media):
    token = media[1].rsplit("/", 1)[1]
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# ------------------------------------------------------------------------------ datasets ---
def test_dataset_upload_is_validated_and_profiled(send, client, admin_headers, isolated_storage):
    answer = send("/datasets", "week 7.csv", GOOD_CSV, headers=admin_headers)
    assert answer.status_code == 201, answer.text
    row = answer.json()
    assert (row["name"], row["kind"], row["status"], row["row_count"]) == ("week 7.csv", "match_results", "validated", 2)
    assert row["profile"]["columns"]
    stored = files_under(isolated_storage / "storage" / "datasets")
    assert len(stored) == 1 and "week" not in stored[0].name
    assert client.get(f"{API}/datasets/{row['id']}", headers=admin_headers).json()["id"] == row["id"]
    assert send("/datasets", "again.csv", GOOD_CSV, headers=admin_headers).status_code == 409
    assert client.delete(f"{API}/datasets/{row['id']}", headers=admin_headers).status_code == 204
    assert files_under(isolated_storage) == []


def test_other_tables_can_be_inspected_but_not_ingested(send, client, admin_headers):
    row = send("/datasets", "scouts.csv", "name,score\nA,1\nB,2\n", headers=admin_headers).json()
    assert (row["kind"], row["status"]) == ("other", "validated")
    assert client.post(f"{API}/datasets/{row['id']}/ingest", headers=admin_headers).status_code == 422


def test_invalid_results_are_reported(send, client, admin_headers):
    row = send("/datasets", "bad.csv", HEADER + "E0,not a date,Arsenal,Derby,x,y,H\n", headers=admin_headers).json()
    assert row["status"] == "invalid"
    assert row["profile"]["issues"]
    assert client.post(f"{API}/datasets/{row['id']}/ingest", headers=admin_headers).status_code == 422


@pytest.mark.parametrize(("name", "content", "status"), [
    ("data.csv", b"PAR1" + b"\x00" * 100, 415), ("data.csv", b"\x80\x04\x95" + b"a" * 100, 415),
    ("data.csv", b"PK\x03\x04" + b"a" * 100, 415), ("data.csv", b"a,b\n1,\x002\n", 415),
    ("data.csv", b"", 422), ("data.csv", b"just one line of text", 422),
])
def test_only_csv_text_is_accepted(send, admin_headers, isolated_storage, name, content, status):
    answer = send("/datasets", name, content, headers=admin_headers)
    assert answer.status_code == status, answer.text
    assert files_under(isolated_storage) == []


def test_ingestion_is_queued_once(send, client, admin_headers):
    row = send("/datasets", "week.csv", GOOD_CSV, headers=admin_headers).json()
    url = f"{API}/datasets/{row['id']}"
    queued = client.post(f"{url}/ingest", headers=admin_headers)
    assert (queued.status_code, queued.json()["kind"]) == (202, "ingestion")
    assert client.post(f"{url}/ingest", headers=admin_headers).status_code == 409
    assert client.delete(url, headers=admin_headers).status_code == 409


def test_builtin_datasets_are_read_only(client, db_session, admin_headers):
    from shared.db.models import Dataset

    db_session.add(Dataset(id=1, name="Built in", kind="match_results", origin="builtin", profile={}, status="ingested"))
    db_session.commit()
    assert client.delete(f"{API}/datasets/1", headers=admin_headers).status_code == 409
    assert client.post(f"{API}/datasets/1/ingest", headers=admin_headers).status_code == 409
    assert client.get(f"{API}/datasets/2", headers=admin_headers).status_code == 404


def test_the_seed_is_untouched_by_uploads(client, auth_headers):
    team = client.get(f"{API}/teams/{ARSENAL}", headers=auth_headers).json()
    assert team["standing"]["played"] == 6
