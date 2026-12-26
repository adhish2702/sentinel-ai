"""Who may call what: authentication, roles and ownership for every route."""

from __future__ import annotations

import re
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest

from shared.db import get_engine, session_scope
from shared.db.models import ChatSession, Job

API = "/api/v1"
PUBLIC = {("GET", "/health"), ("GET", "/public/overview"), ("POST", "/auth/register"), ("POST", "/auth/login"),
          ("POST", "/auth/forgot-password"), ("POST", "/auth/reset-password"),
          ("GET", "/public/phone"), ("GET", "/public/phone/android"), ("GET", "/media/{token}")}
ADMIN_ONLY = {
    ("POST", "/models/train"), ("POST", "/models/{model_id}/activate"), ("POST", "/monitoring/drift"),
    ("POST", "/datasets"), ("POST", "/datasets/{dataset_id}/ingest"), ("DELETE", "/datasets/{dataset_id}"),
    ("GET", "/users"), ("PATCH", "/users/{user_id}"),
}
BODIES = {"/models/train": {"pipeline": "xg"}, "/users/{user_id}": {"is_active": True}}


def operations(app) -> list[tuple[str, str]]:
    return [(method.upper(), path.removeprefix(API)) for path, item in app.openapi()["paths"].items() for method in item]


def concrete(path: str) -> str:
    path = re.sub(r"\{(job_id|session_id)\}", str(uuid.uuid4()), path)
    return API + re.sub(r"\{\w+\}", "1", path)


def test_every_route_needs_a_user_unless_public(client, _app):
    routes = operations(_app)
    assert len(routes) > 55
    for method, path in routes:
        if (method, path) not in PUBLIC:
            assert client.request(method, concrete(path)).status_code == 401, f"{method} {path}"


def test_admin_routes_reject_analysts(client, _app, auth_headers):
    assert ADMIN_ONLY <= set(operations(_app))
    for method, path in ADMIN_ONLY:
        answer = client.request(method, concrete(path), headers=auth_headers, json=BODIES.get(path))
        assert answer.status_code == 403, f"{method} {path}"


@pytest.fixture
def stranger(make_user, headers_for):
    return headers_for(make_user("stranger@example.com"))


def test_chat_sessions_belong_to_their_owner(client, analyst, auth_headers, admin_headers, stranger):
    session_id = client.post(f"{API}/analyst/sessions", headers=auth_headers).json()["id"]
    url = f"{API}/analyst/sessions/{session_id}"
    for headers in (stranger, admin_headers):
        assert client.get(url, headers=headers).status_code == 404
        assert client.delete(url, headers=headers).status_code == 404
        assert client.post(f"{url}/messages", headers=headers, json={"content": "hello"}).status_code == 404
        assert client.get(f"{API}/analyst/sessions", headers=headers).json() == []
    assert client.get(url, headers=auth_headers).status_code == 200
    with session_scope() as session:
        assert session.get(ChatSession, uuid.UUID(session_id)).user_id == analyst.id


@pytest.fixture
def video_job(analyst) -> str:
    with session_scope() as session:
        job = Job(kind="video", title="clip", status="queued", payload={"source": "source.mp4"}, user_id=analyst.id)
        session.add(job)
        session.flush()
        return str(job.id)


def test_videos_belong_to_their_owner(client, video_job, auth_headers, admin_headers, stranger):
    url = f"{API}/videos/{video_job}"
    for headers in (stranger, admin_headers):
        assert client.get(url, headers=headers).status_code == 404
        assert client.post(f"{url}/cancel", headers=headers).status_code == 404
        assert client.delete(url, headers=headers).status_code == 404
        assert client.get(f"{API}/videos", headers=headers).json() == []
    assert client.get(url, headers=auth_headers).status_code == 200


def test_jobs_are_visible_to_owner_and_admins(client, video_job, auth_headers, admin_headers, stranger):
    url = f"{API}/jobs/{video_job}"
    assert client.get(url, headers=stranger).status_code == 404
    assert client.get(f"{url}/logs", headers=stranger).status_code == 404
    assert client.get(f"{API}/jobs", headers=stranger).json() == []
    for headers in (auth_headers, admin_headers):
        assert client.get(url, headers=headers).status_code == 200
        assert client.get(f"{url}/logs", headers=headers).status_code == 200
        assert [j["id"] for j in client.get(f"{API}/jobs", headers=headers).json()] == [video_job]


def test_a_video_route_does_not_serve_other_job_kinds(client, admin, admin_headers):
    with session_scope() as session:
        job = Job(kind="training", title="t", status="queued", payload={}, user_id=admin.id)
        session.add(job)
        session.flush()
        job_id = job.id
    assert client.get(f"{API}/videos/{job_id}", headers=admin_headers).status_code == 404


def test_user_administration(client, admin, analyst, admin_headers):
    listed = client.get(f"{API}/users", headers=admin_headers).json()
    assert {u["email"] for u in listed} == {admin.email, analyst.email}
    assert all("password" not in key for u in listed for key in u)
    promoted = client.patch(f"{API}/users/{analyst.id}", headers=admin_headers, json={"role": "admin"})
    assert promoted.json()["role"] == "admin"
    assert client.patch(f"{API}/users/{admin.id}", headers=admin_headers, json={"role": "analyst"}).status_code == 200
    assert client.patch(f"{API}/users/{analyst.id}", headers=admin_headers, json={}).status_code == 403


def test_the_last_admin_is_protected(client, admin, admin_headers):
    for change in ({"role": "analyst"}, {"is_active": False}):
        assert client.patch(f"{API}/users/{admin.id}", headers=admin_headers, json=change).status_code == 409
    assert client.patch(f"{API}/users/999999", headers=admin_headers, json={}).status_code == 404
    assert client.patch(f"{API}/users/{admin.id}", headers=admin_headers, json={"role": "owner"}).status_code == 422


def test_a_burst_of_requests_does_not_run_out_of_connections(client, auth_headers, monkeypatch):
    """More requests at once than there are connections. A request that kept its connection between the
    login check and the route would block the others, and wait for one of their threads itself."""
    monkeypatch.setattr(get_engine().pool, "_timeout", 3)  # 30 seconds outside this test
    burst = 60
    everyone_ready = threading.Barrier(burst)

    def visit(index: int) -> int:
        everyone_ready.wait(timeout=10)
        return client.get(API + ("/jobs", "/auth/me", "/teams")[index % 3], headers=auth_headers).status_code

    with ThreadPoolExecutor(burst) as pool:
        assert Counter(pool.map(visit, range(burst))) == {200: burst}
