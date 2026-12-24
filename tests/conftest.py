"""Shared fixtures: ``db_session``, ``client``, ``auth_headers``, ``admin_headers``, ``make_user``.

The environment is prepared before anything reads the settings, so no test can reach the real
``sentinel`` database or a remote language model. The database itself is only touched by tests that
ask for one of the fixtures above; each pytest process (and each xdist worker) gets its own.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterator

import pytest
from sqlalchemy import Connection, create_engine, make_url, text

from shared.config import REPO_ROOT, Settings, get_settings
from shared.db import SessionLocal, get_engine, session_scope

BASE_NAME = "sentinel_test"
_real_url = make_url(Settings().database_url)


def _use_database(name: str) -> None:
    assert name.startswith(BASE_NAME), "tests may only use databases named sentinel_test*"
    os.environ["SENTINEL_DATABASE_URL"] = _real_url.set(database=name).render_as_string(hide_password=False)
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_engine.cache_clear()
    get_settings.cache_clear()


os.environ |= {
    "SENTINEL_ENVIRONMENT": "test",
    "SENTINEL_JWT_SECRET": "integration-tests-only-secret-0123456789abcdef",
    "SENTINEL_ADMIN_EMAIL": "admin@sentinel.local",
    "SENTINEL_ADMIN_PASSWORD": "",
    "SENTINEL_ALLOW_REGISTRATION": "true",
    "SENTINEL_LLM_PROVIDER": "grounded_fallback",
    "SENTINEL_EMBEDDED_WORKER": "false",
    "SENTINEL_WARM_ENGINES": "false",
}
_use_database(BASE_NAME)

# Children first. Football tables are seeded once and are read-only for most tests.
MUTABLE_TABLES = ("job_logs", "jobs", "chat_messages", "chat_sessions", "prediction_logs", "datasets", "anomalies",
                  "player_profiles", "model_versions", "users")


def _reserve(connection: Connection) -> str:
    """First database name that no other pytest process is using, created when missing."""
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    base = f"{BASE_NAME}_{worker}" if worker else BASE_NAME
    for name in (base, *(f"{base}_{n}" for n in range(2, 9))):
        if connection.scalar(text("select pg_try_advisory_lock(hashtext(:name))"), {"name": name}):
            if not connection.scalar(text("select 1 from pg_database where datname = :name"), {"name": name}):
                connection.execute(text(f'create database "{name}"'))
            return name
    raise RuntimeError("Too many pytest processes are using the test databases")


@pytest.fixture(scope="session")
def database() -> Iterator[None]:
    """Migrated and seeded test database for this process."""
    from alembic import command
    from alembic.config import Config

    from tests.integration.seed import seed

    # the reservation lasts as long as this connection
    keeper = create_engine(_real_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with keeper.connect() as reservation:
        _use_database(_reserve(reservation))
        with get_engine().begin() as connection:
            assert connection.scalar(text("select current_database()")).startswith(BASE_NAME)
            connection.execute(text("drop schema public cascade"))
            connection.execute(text("create schema public"))
        config = Config(str(REPO_ROOT / "alembic.ini"))
        config.set_main_option("sqlalchemy.url", os.environ["SENTINEL_DATABASE_URL"].replace("%", "%%"))
        command.upgrade(config, "head")
        with session_scope() as session:
            seed(session)
        yield
        get_engine().dispose()
    keeper.dispose()


@pytest.fixture
def clean_database(database: None) -> Iterator[None]:
    """Everything a test wrote outside the football tables is removed afterwards."""
    yield
    with get_engine().begin() as connection:
        for table in MUTABLE_TABLES:
            connection.execute(text(f"delete from {table}"))


@pytest.fixture
def db_session(clean_database: None) -> Iterator:
    session = SessionLocal()
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def isolated_storage(tmp_path, monkeypatch):
    """Uploads, models and exports go to a temporary folder. Returns the runtime directory."""
    settings = get_settings()
    monkeypatch.setattr(settings, "runtime_dir", tmp_path / "runtime")
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    settings.ensure_dirs()
    return settings.runtime_dir


@pytest.fixture(scope="session")
def _app(database: None):
    # the app configures JSON logging on import; pytest keeps its own handlers
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    from backend.main import app

    root.handlers = handlers
    root.setLevel(level)
    return app


@pytest.fixture
def client(_app, clean_database: None, isolated_storage):
    """HTTP client of the real application with fresh caches and rate limits."""
    from fastapi.testclient import TestClient

    from backend.core import cache
    from backend.core.ratelimit import limiter

    cache.clear()
    limiter.reset()
    with TestClient(_app) as test_client:
        yield test_client
    cache.clear()


TEST_PASSWORD = "correct horse battery"
_password_hashes: dict[str, str] = {}


@pytest.fixture
def make_user(clean_database: None) -> Callable[..., object]:
    """``make_user("a@example.com", role="analyst")`` -> stored User, password TEST_PASSWORD."""
    from backend.core.security import hash_password
    from shared.db.models import User

    def create(email: str, *, role: str = "analyst", is_active: bool = True):
        digest = _password_hashes.setdefault(TEST_PASSWORD, "") or hash_password(TEST_PASSWORD)
        _password_hashes[TEST_PASSWORD] = digest
        with session_scope() as session:
            user = User(email=email, display_name=email.split("@")[0], password_hash=digest, role=role,
                        is_active=is_active, preferences={})
            session.add(user)
        return user

    return create


@pytest.fixture
def headers_for() -> Callable[..., dict[str, str]]:
    from backend.core.security import create_access_token

    return lambda user: {"Authorization": f"Bearer {create_access_token(user)[0]}"}


@pytest.fixture
def analyst(make_user):
    return make_user("analyst@example.com")


@pytest.fixture
def admin(make_user):
    return make_user("root@example.com", role="admin")


@pytest.fixture
def auth_headers(analyst, headers_for) -> dict[str, str]:
    return headers_for(analyst)


@pytest.fixture
def admin_headers(admin, headers_for) -> dict[str, str]:
    return headers_for(admin)
