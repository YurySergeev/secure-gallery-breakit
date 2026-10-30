"""Database helper. Every query goes through here, and only with %s parameters (SR-2).

    fetch_one("SELECT id, username FROM users WHERE lower(username) = lower(%s)", (name,))

Never build SQL with f-strings, + or .format(). The LiteralString type lets a type checker
flag SQL that was built from variables.
"""
import os
import re
from collections.abc import Sequence
from contextlib import contextmanager
from typing import Any, LiteralString

import psycopg
from flask import Flask, g
from psycopg.rows import dict_row


_TIMEZONE_RE = re.compile(r"^[A-Za-z_]+(/[A-Za-z_+-]+){0,2}$")


def _timezone() -> str:
    """The gallery's local time zone: shown times and date filters follow its calendar day."""
    tz = os.environ.get("APP_TIMEZONE", "America/New_York")
    return tz if _TIMEZONE_RE.fullmatch(tz) else "UTC"


def _connect() -> psycopg.Connection:
    return psycopg.connect(
        host=os.environ.get("DATABASE_HOST", "localhost"),
        port=int(os.environ.get("DATABASE_PORT", "5432")),
        dbname=os.environ.get("DATABASE_NAME", "gallery"),
        user=os.environ.get("DATABASE_USER", "gallery_app"),
        password=os.environ.get("APP_DB_PASSWORD", ""),
        connect_timeout=5,
        options="-c TimeZone=" + _timezone(),
        row_factory=dict_row,
    )


def get_conn() -> psycopg.Connection:
    """One connection per request, closed when the request ends."""
    if "db_conn" not in g:
        g.db_conn = _connect()
    return g.db_conn


def _check(sql: str, params: Sequence[Any]) -> None:
    if not isinstance(sql, str):
        raise TypeError("SQL must be a plain string with %s placeholders")
    if sql.count("%s") != len(params):
        raise ValueError("Every value must be passed as a %s parameter")


def fetch_one(sql: LiteralString, params: Sequence[Any] = ()) -> dict | None:
    _check(sql, params)
    with get_conn().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def fetch_all(sql: LiteralString, params: Sequence[Any] = ()) -> list[dict]:
    _check(sql, params)
    with get_conn().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def execute(sql: LiteralString, params: Sequence[Any] = ()) -> int:
    """Runs an INSERT, UPDATE or DELETE and returns the number of rows changed."""
    _check(sql, params)
    with get_conn().cursor() as cur:
        cur.execute(sql, params)
        return cur.rowcount


@contextmanager
def transaction():
    """All statements inside commit together, or none do (used for gallery events, SR-10)."""
    with get_conn().transaction():
        yield


def ping() -> bool:
    try:
        return fetch_one("SELECT 1 AS ok") is not None
    except psycopg.Error:
        return False


def _close(exc: BaseException | None) -> None:
    conn = g.pop("db_conn", None)
    if conn is not None:
        if exc is None:
            conn.commit()
        else:
            conn.rollback()
        conn.close()


def init_app(app: Flask) -> None:
    app.teardown_appcontext(_close)
