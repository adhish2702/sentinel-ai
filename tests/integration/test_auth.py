from __future__ import annotations

import datetime as dt
import re
import smtplib
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest
from sqlalchemy import select

from backend.core import mail, security
from backend.core.config import get_backend_settings, validate_startup_settings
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


# ------------------------------------------------------------------------- password reset ---
NEW_PASSWORD = "a-brand-new-password"


def ask_for_link(client, email="analyst@example.com", **request):
    return client.post(f"{API}/auth/forgot-password", json={"email": email}, **request)


def saved_token(email="analyst@example.com") -> str:
    """The token in the message that was saved because the tests have no mail server."""
    text = (mail.outbox() / f"{email}.txt").read_text(encoding="utf-8")
    return re.search(r"^http://localhost:5173/reset-password#token=(\S+)$", text, re.MULTILINE)[1]


def use_token(client, token, password=NEW_PASSWORD):
    return client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": password})


def test_password_reset(client, auth_headers):
    asked = ask_for_link(client, "Analyst@Example.com")
    assert asked.status_code == 202
    assert asked.json() == {"sends_email": False, "valid_minutes": 30}
    token = saved_token()

    changed = use_token(client, token)
    assert changed.status_code == 200
    assert client.get(f"{API}/auth/me", headers=bearer(changed.json()["access_token"])).status_code == 200
    assert client.get(f"{API}/auth/me", headers=auth_headers).status_code == 401  # signed out everywhere else
    login = {"email": "analyst@example.com"}
    assert client.post(f"{API}/auth/login", json={**login, "password": TEST_PASSWORD}).status_code == 401
    assert client.post(f"{API}/auth/login", json={**login, "password": NEW_PASSWORD}).status_code == 200

    again = use_token(client, token, "yet-another-password")
    assert again.status_code == 422
    assert "already used" in again.json()["detail"]


def test_a_reset_link_works_once_even_when_used_twice_at_the_same_moment(client, analyst):
    token = security.create_reset_token(analyst)
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda n: use_token(client, token, f"password-number-{n}").status_code, range(4)))
    assert sorted(codes) == [200, 422, 422, 422]


def test_asking_for_a_link_does_not_show_which_accounts_exist(client, analyst, make_user):
    make_user("disabled@example.com", is_active=False)
    emails = ("analyst@example.com", "nobody@example.com", "disabled@example.com")
    answers = [ask_for_link(client, email) for email in emails]
    assert {a.status_code for a in answers} == {202}
    assert len({a.text for a in answers}) == 1
    assert [f.name for f in mail.outbox().iterdir()] == ["analyst@example.com.txt"]
    for email in emails:
        codes = [ask_for_link(client, email).status_code for _ in range(5)]
        assert codes == [202] * 4 + [429], email


def test_a_failing_mail_server_does_not_change_the_answer(client, analyst, monkeypatch, caplog):
    def refuse(*_):
        raise smtplib.SMTPServerDisconnected("gone")

    monkeypatch.setattr(mail, "send", refuse)
    assert ask_for_link(client).status_code == 202
    assert "could not be sent" in caplog.text
    assert "token=" not in caplog.text


def test_bad_reset_tokens_are_rejected(client, analyst, make_user):
    claims = {"sub": str(analyst.id), "exp": dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5),
              "stamp": security._credential_stamp(analyst)}

    def signed(key="reset", **change):
        body = {k: v for k, v in (claims | change).items() if v is not None}
        return jwt.encode(body, security._key(key), algorithm="HS256")

    bad = {
        "an access token": security.create_access_token(analyst)[0],
        "key of access tokens": signed("access"),
        "expired": signed(exp=dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)),
        "no expiry": signed(exp=None),
        "older password": signed(stamp="0" * 16),
        "another user": signed(sub="999999"),
        "disabled account": security.create_reset_token(make_user("disabled@example.com", is_active=False)),
        "garbage": "abc",
    }
    for reason, token in bad.items():
        assert use_token(client, token).status_code == 422, reason
    assert use_token(client, signed(), "short").status_code == 422
    assert client.get(f"{API}/auth/me", headers=bearer(signed())).status_code == 401, "a reset link is no session"
    assert use_token(client, signed()).status_code == 200


def test_the_link_ignores_the_host_header_and_the_message_ignores_the_display_name(client, analyst, db_session):
    db_session.get(User, analyst.id).display_name = "Claim your prize at evil.example"
    db_session.commit()
    ask_for_link(client, headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example"})
    assert "evil.example" not in (mail.outbox() / "analyst@example.com.txt").read_text(encoding="utf-8")


def test_an_address_cannot_choose_the_folder_of_its_message(client, make_user):
    make_user("../../up/x@example.com")
    mail.send("../../up/x@example.com", "Subject", "Text")
    assert [f.name for f in mail.outbox().iterdir()] == [".._.._up_x@example.com.txt"]


def test_reset_mail_goes_through_the_mail_server(client, analyst, monkeypatch):
    calls = []

    class Server:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            calls.append(("quit",))

        def starttls(self, context):
            assert context.check_hostname
            calls.append(("starttls",))

        def login(self, username, password):
            calls.append(("login", username, password))

        def send_message(self, message):
            calls.append(("send", message["From"], message["To"], message.get_content()))

    settings = get_backend_settings()
    for name, value in {"smtp_host": "smtp.example.com", "smtp_username": "app@example.com",
                        "smtp_password": "mail-password", "public_url": "https://sentinel.example.com/"}.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(smtplib, "SMTP", Server)

    assert ask_for_link(client).json()["sends_email"] is True
    assert [c[0] for c in calls] == ["connect", "starttls", "login", "send", "quit"]
    assert calls[3][1:3] == ("app@example.com", "analyst@example.com")
    link = re.search(r"https://sentinel\.example\.com/reset-password#token=(\S+)", calls[3][3])
    assert use_token(client, link[1]).status_code == 200
    assert not mail.outbox().exists()


# -------------------------------------------------------------------------- startup rules ---
def test_refuses_to_start_with_a_mail_server_but_no_sender(monkeypatch):
    monkeypatch.setattr(get_backend_settings(), "smtp_host", "smtp.example.com")
    with pytest.raises(RuntimeError, match="SENTINEL_SMTP_FROM"):
        validate_startup_settings()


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
