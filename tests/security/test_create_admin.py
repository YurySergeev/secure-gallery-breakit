"""flask create-admin: validates input before touching the database and never echoes the password."""
import pytest
from argon2 import PasswordHasher

from app import create_app
from app.cli import hash_password


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-only-" + "x" * 40)
    monkeypatch.setenv("DATABASE_HOST", "127.0.0.1")
    monkeypatch.setenv("DATABASE_PORT", "1")  # nothing listens here
    return create_app({"TESTING": True}).test_cli_runner()


def test_password_is_hashed_with_argon2id():
    # SR-1: matches the password_is_argon2id_hash CHECK in schema.sql
    password_hash = hash_password("long enough password")
    assert password_hash.startswith("$argon2id$")
    assert PasswordHasher().verify(password_hash, "long enough password")


def test_short_password_is_rejected(runner):
    # SR-1: at least 12 characters
    result = runner.invoke(args=["create-admin", "--username", "admin1"], input="short\nshort\n")
    assert result.exit_code != 0
    assert "12 to 128" in result.output


def test_overlong_password_is_rejected(runner):
    long_pw = "x" * 129
    result = runner.invoke(args=["create-admin", "--username", "admin1"], input=f"{long_pw}\n{long_pw}\n")
    assert result.exit_code != 0


@pytest.mark.parametrize("username", ["ab", "bad name", "admin';--", "x" * 33])
def test_bad_username_is_rejected(runner, username):
    # SR-9: same allow-list as the database CHECK
    result = runner.invoke(args=["create-admin", "--username", username], input="long enough password\n" * 2)
    assert result.exit_code != 0
    assert "username" in result.output.lower()


def test_password_is_not_echoed_and_db_errors_are_generic(runner):
    # SR-12/SR-13: hidden prompt; a database outage gives a short message, not a traceback
    result = runner.invoke(args=["create-admin", "--username", "admin1"], input="correct horse battery\n" * 2)
    assert result.exit_code != 0
    assert "correct horse battery" not in result.output
    assert "Traceback" not in result.output
    assert "Can't reach the database" in result.output
