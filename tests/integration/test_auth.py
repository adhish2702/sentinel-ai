from __future__ import annotations

import datetime as dt

import jwt
import pytest
from sqlalchemy import select

from backend.core import security
from backend.core.config import validate_startup_settings
from backend.services.auth import ensure_admin
from shared.config import get_settings
from shared.db.models import User
from tests.conftest import TEST_PASSWORD

API = "/api/v1"
NEW_USER = {"email": "New.User@Example.com", "display_name": "New User", "password": "a-long-password"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_login_and_profile(client):
    created = client.post(f"{API}/auth/register", json=NEW_USER)
    assert created.status_code == 201
    assert created.json()["user"]["email"] == "new.user@example.com"
    assert created.json()["user"]["role"] == "analyst"
    assert "password" not in created.text

    login = client.post(f"{API}/auth/login", json={"email": "NEW.user@example.com", "password": NEW_USER["password"]})
    assert login.status_code == 200
    headers = bearer(login.json()["access_token"])
    assert client.get(f"{API}/auth/me", headers=headers).json()["display_name"] == "New User"

    updated = client.patch(f"{API}/auth/me", headers=headers,
                           json={"display_name": "Renamed", "preferences": {"default_season": "2015/2016"}})
    assert updated.json()["display_name"] == "Renamed"
    assert client.get(f"{API}/auth/me", headers=headers).json()["preferences"] == {"default_season": "2015/2016"}


def test_role_cannot_be_chosen_at_registration(client):
    created = client.post(f"{API}/auth/register", json={**NEW_USER, "role": "admin", "is_active": True})
    assert created.json()["user"]["role"] == "analyst"


def test_duplicate_email_is_a_conflict(client):
    assert client.post(f"{API}/auth/register", json=NEW_USER).status_code == 201
    again = client.post(f"{API}/auth/register", json={**NEW_USER, "email": "new.user@EXAMPLE.com"})
    assert again.status_code == 409


@pytest.mark.parametrize("change", [{"password": "short"}, {"email": "not-an-email"}, {"display_name": "x"},
                                    {"display_name": "   "}, {"display_name": "nul\x00byte"}])
def test_registration_validation(client, change):
    assert client.post(f"{API}/auth/register", json={**NEW_USER, **change}).status_code == 422


def test_registration_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    assert client.post(f"{API}/auth/register", json=NEW_USER).status_code == 403


def test_login_failures_look_the_same(client, make_user):
    make_user("known@example.com")
    make_user("disabled@example.com", is_active=False)
    answers = [
        client.post(f"{API}/auth/login", json={"email": email, "password": password})
        for email, password in (("known@example.com", "wrong-password"), ("nobody@example.com", "wrong-password"),
                                ("disabled@example.com", TEST_PASSWORD))
    ]
    assert {r.status_code for r in answers} == {401}
    assert len({r.text for r in answers}) == 1


def test_unknown_email_still_verifies_a_hash(client, monkeypatch):
    """The timing defence: the hasher must run although there is no user."""
    calls = []
    real = security._hasher

    class Spy:
        def verify(self, stored, password):
            calls.append(stored)
            return real.verify(stored, password)

    monkeypatch.setattr(security, "_hasher", Spy())
    client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "whatever-it-is"})
    assert calls == [security._DUMMY_HASH]


def test_login_is_rate_limited_per_account(client, make_user):
    make_user("known@example.com")
    body = {"email": "known@example.com", "password": "wrong-password"}
    codes = [client.post(f"{API}/auth/login", json=body).status_code for _ in range(9)]
    assert codes == [401] * 8 + [429]
    blocked = client.post(f"{API}/auth/login", json={**body, "password": TEST_PASSWORD})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_default_admin_domain_can_log_in(client, make_user):
    # EmailStr rejects ".local" unless the backend allows the configured admin domain
    make_user("admin@sentinel.local", role="admin")
    answer = client.post(f"{API}/auth/login", json={"email": "admin@sentinel.local", "password": TEST_PASSWORD})
    assert answer.status_code == 200
    assert answer.json()["user"]["role"] == "admin"


# -------------------------------------------------------------------------------- tokens ---
def forge(user, key: bytes | str | None = None, algorithm: str = "HS256", **claims) -> str:
    now = dt.datetime.now(dt.UTC)
    body = {"sub": str(user.id), "iat": now, "exp": now + dt.timedelta(hours=1),
            "stamp": security._credential_stamp(user), **claims}
    return jwt.encode({k: v for k, v in body.items() if v is not None},
                      security._key("access") if key is None else key, algorithm=algorithm)


def test_a_correctly_built_token_works(client, analyst):
    assert client.get(f"{API}/auth/me", headers=bearer(forge(analyst))).status_code == 200


def test_bad_tokens_are_rejected(client, analyst):
    past = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
    good = forge(analyst)
    header, payload, signature = good.split(".")
    bad = {
        "expired": forge(analyst, exp=past),
        "wrong key": forge(analyst, key="x" * 48),
        "raw secret instead of the derived key": forge(analyst, key=get_settings().jwt_secret),
        "media key": forge(analyst, key=security._key("media")),
        "no signature": forge(analyst, key="", algorithm="none"),
        "other algorithm": forge(analyst, algorithm="HS512"),
        "no expiry": forge(analyst, exp=None),
        "no subject": forge(analyst, sub=None),
        "strange subject": forge(analyst, sub="1 or 1=1"),
        "unknown user": forge(analyst, sub="999999"),
        "old password": forge(analyst, stamp="0" * 16),
        "tampered payload": f"{header}.{payload[:-2]}AA.{signature}",
        "garbage": "abc",
    }
    for reason, token in bad.items():
        answer = client.get(f"{API}/auth/me", headers=bearer(token))
        assert answer.status_code == 401, reason
        assert answer.headers["WWW-Authenticate"] == "Bearer", reason


def test_role_in_the_token_is_ignored(client, analyst):
    token = forge(analyst, role="admin", is_admin=True)
    assert client.get(f"{API}/users", headers=bearer(token)).status_code == 403


def test_deactivation_ends_the_session(client, analyst, auth_headers, admin_headers):
    assert client.get(f"{API}/auth/me", headers=auth_headers).status_code == 200
    client.patch(f"{API}/users/{analyst.id}", headers=admin_headers, json={"is_active": False})
    assert client.get(f"{API}/auth/me", headers=auth_headers).status_code == 401


def test_password_change_signs_out_older_sessions(client, auth_headers):
    url, new = f"{API}/auth/change-password", "another-long-password"
    wrong = client.post(url, headers=auth_headers, json={"current_password": "nope", "new_password": new})
    assert wrong.status_code == 422
    changed = client.post(url, headers=auth_headers, json={"current_password": TEST_PASSWORD, "new_password": new})
    assert changed.status_code == 200
    assert client.get(f"{API}/auth/me", headers=auth_headers).status_code == 401
    assert client.get(f"{API}/auth/me", headers=bearer(changed.json()["access_token"])).status_code == 200
    login = {"email": "analyst@example.com"}
    assert client.post(f"{API}/auth/login", json={**login, "password": TEST_PASSWORD}).status_code == 401
    assert client.post(f"{API}/auth/login", json={**login, "password": new}).status_code == 200


def test_oversized_preferences_are_rejected(client, auth_headers):
    answer = client.patch(f"{API}/auth/me", headers=auth_headers, json={"preferences": {"x": "y" * 9000}})
    assert answer.status_code == 422


# -------------------------------------------------------------------------- startup rules ---
@pytest.mark.parametrize("secret", ["", "too-short"])
def test_refuses_to_start_with_a_weak_secret(monkeypatch, secret):
    monkeypatch.setattr(get_settings(), "jwt_secret", secret)
    with pytest.raises(RuntimeError, match="SENTINEL_JWT_SECRET"):
        validate_startup_settings()


def test_admin_bootstrap(db_session, monkeypatch, caplog):
    ensure_admin(db_session)  # no password configured
    assert db_session.scalar(select(User)) is None
    assert "ADMIN_PASSWORD is not set" in caplog.text

    monkeypatch.setattr(get_settings(), "admin_password", "bootstrap-password")
    ensure_admin(db_session)
    ensure_admin(db_session)
    created = db_session.scalars(select(User)).all()
    assert [(u.email, u.role) for u in created] == [("admin@sentinel.local", "admin")]
    assert security.verify_password("bootstrap-password", created[0].password_hash)
    assert "bootstrap-password" not in caplog.text
