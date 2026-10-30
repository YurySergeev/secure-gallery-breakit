import os
import secrets
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from argon2 import PasswordHasher

from app import create_app, security
from app.extensions import limiter

# Database tests need a Postgres superuser DSN, e.g. "host=127.0.0.1 port=5433 user=postgres password=...".
# Without it they are skipped. docker compose --profile test run --rm tests sets it.
ADMIN_DSN = os.environ.get("TEST_PG_ADMIN_DSN")
APP_PW = os.environ.get("APP_DB_PASSWORD", "test-only-app-pw")
ROOT = Path(__file__).resolve().parents[1]
TABLES = "audit_logs, sessions, gallery_events, person_state, users, persons, rooms"


@pytest.fixture(autouse=True, scope="session")
def fast_password_hashing():
    """Cheap Argon2id settings so the suite runs quickly; the app's real settings are unchanged."""
    original = security._hasher
    security._hasher = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
    yield
    security._hasher = original


@pytest.fixture
def client(monkeypatch):
    """An app with a test secret key and no database (nothing listens on port 1)."""
    monkeypatch.setenv("SECRET_KEY", "test-only-" + "x" * 40)
    monkeypatch.setenv("DATABASE_HOST", "127.0.0.1")
    monkeypatch.setenv("DATABASE_PORT", "1")
    return create_app({"TESTING": True}).test_client()


@pytest.fixture(scope="session")
def test_db():
    """A throwaway database with schema.sql loaded, dropped at the end of the run."""
    if not ADMIN_DSN:
        pytest.skip("TEST_PG_ADMIN_DSN not set")
    name = "gallery_test_" + secrets.token_hex(4)
    with psycopg.connect(ADMIN_DSN, autocommit=True) as c:
        # reuses the existing gallery_app role (and its password) if there is one; never alters it
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = 'gallery_app'").fetchone():
            c.execute(sql.SQL("CREATE ROLE gallery_app LOGIN PASSWORD {}").format(sql.Literal(APP_PW)))
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    dsn = f"{ADMIN_DSN} dbname={name}"
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute((ROOT / "database/schema.sql").read_text(encoding="utf-8"))  # no params, so % is not parsed
    yield dsn, name
    with psycopg.connect(ADMIN_DSN, autocommit=True) as c:
        c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def admin_db(test_db):
    """Superuser connection to the test database, for arranging data and checking results. Starts from seed.sql."""
    dsn, _ = test_db
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
        c.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")  # test-only, constant string
        c.execute((ROOT / "database/seed.sql").read_text(encoding="utf-8"))
        yield c


@pytest.fixture
def app(admin_db, test_db, monkeypatch):
    """The real app, connected to the test database as gallery_app."""
    info = conninfo_to_dict(ADMIN_DSN)
    monkeypatch.setenv("SECRET_KEY", "test-only-" + "x" * 40)
    monkeypatch.setenv("DATABASE_HOST", info.get("host", "localhost"))
    monkeypatch.setenv("DATABASE_PORT", str(info.get("port", 5432)))
    monkeypatch.setenv("DATABASE_NAME", test_db[1])
    monkeypatch.setenv("DATABASE_USER", "gallery_app")
    monkeypatch.setenv("APP_DB_PASSWORD", APP_PW)
    application = create_app({"TESTING": True, "LOGIN_RATE_LIMIT": "1000 per minute"})
    limiter.reset()
    return application


@pytest.fixture
def web(app):
    return app.test_client()
