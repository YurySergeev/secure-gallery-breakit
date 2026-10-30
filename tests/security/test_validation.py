"""SR-9: every parser accepts only the documented format and never echoes the input in its message."""
from datetime import date
from urllib.parse import quote

import pytest
from helpers import PW, add_user, csrf, login, post

from app.validation import (ValidationError, check_new_password, clean_text, parse_choice, parse_date, parse_id,
                            parse_page, parse_username)

HOSTILE = "' OR 1=1 --"


@pytest.mark.parametrize("raw, expected", [("1", 1), ("42", 42), ("9223372036854775807", 2**63 - 1)])
def test_parse_id_accepts_bigint_range(raw, expected):
    assert parse_id(raw, "person") == expected


@pytest.mark.parametrize("raw", ["", "0", "-1", "+1", "1.0", " 1", "abc", "9223372036854775808",
                                 "99999999999999999999", "１", HOSTILE, None])
def test_parse_id_rejects_everything_else(raw):
    with pytest.raises(ValidationError):
        parse_id(raw, "person")


def test_parse_id_optional_empty_is_none():
    assert parse_id("", "room", required=False) is None
    with pytest.raises(ValidationError):
        parse_id("x", "room", required=False)


def test_parse_choice():
    assert parse_choice("guest", ("guest", "employee"), "role") == "guest"
    for raw in ["Guest", "superadmin", "", None]:
        with pytest.raises(ValidationError):
            parse_choice(raw, ("guest", "employee"), "role")


def test_clean_text_strips_and_limits():
    assert clean_text("  Mona Lisa  ", "name", 100) == "Mona Lisa"
    assert clean_text("x" * 100, "name", 100) == "x" * 100
    for raw in ["", "   ", "x" * 101, "a\x00b", "line\nbreak", "tab\there", "del\x7f", None]:
        with pytest.raises(ValidationError):
            clean_text(raw, "name", 100)


def test_clean_text_keeps_markup_literally():
    # output escaping, not input filtering, stops XSS (SR-8)
    assert clean_text("<script>alert(1)</script>", "name", 100) == "<script>alert(1)</script>"


def test_parse_username():
    assert parse_username("mr.a_b-1") == "mr.a_b-1"
    for raw in ["ab", "x" * 33, "bad name", "admin';--", "ad\x00min", "", None]:
        with pytest.raises(ValidationError):
            parse_username(raw)


def test_check_new_password_length():
    assert check_new_password("x" * 12) == "x" * 12
    assert check_new_password("x" * 128) == "x" * 128
    for raw in ["x" * 11, "x" * 129, "", None]:
        with pytest.raises(ValidationError):
            check_new_password(raw)


def test_parse_date():
    assert parse_date("", "from") is None
    assert parse_date("2026-10-01", "from") == date(2026, 10, 1)
    for raw in ["2026-02-30", "20261001", "2026-1-1", "1999-12-31", "2101-01-01", "2026-10-01T00:00", HOSTILE, None]:
        with pytest.raises(ValidationError):
            parse_date(raw, "from")


def test_parse_page():
    assert parse_page("") == 1
    assert parse_page("3") == 3
    for raw in ["0", "-1", "10001", "99999999999", "abc", None]:
        with pytest.raises(ValidationError):
            parse_page(raw)


def test_messages_never_echo_input():
    for fn, args in [(parse_id, (HOSTILE, "person")), (parse_username, (HOSTILE,)),
                     (parse_date, (HOSTILE, "from")), (parse_choice, (HOSTILE, ("a",), "role"))]:
        with pytest.raises(ValidationError) as e:
            fn(*args)
        assert "OR 1=1" not in str(e.value)


# Hostile input over HTTP (SR-2, SR-9): a clean 4xx or stored literally, never a 500 --------------

SQLI = ["' OR 1=1 --", "1;DROP TABLE users", "admin'--", "1 UNION SELECT password_hash FROM users"]


@pytest.fixture
def boss(web, admin_db):
    add_user(admin_db, "boss", "admin")
    login(web, "boss")
    return web


@pytest.mark.parametrize("value", SQLI)
def test_sqli_in_login_is_just_a_failed_login(web, admin_db, value):
    add_user(admin_db, "alice", "employee")
    assert login(web, value, value).status_code == 401
    assert login(web, "alice", value).status_code == 401
    assert admin_db.execute("SELECT count(*) AS n FROM users").fetchone()["n"] == 1


@pytest.mark.parametrize("value", SQLI)
def test_sqli_in_query_filters_is_rejected(boss, value):
    for path in ["/history?person=", "/history?room=", "/history?from=", "/history?page=", "/admin/audit?user=",
                 "/admin/audit?outcome="]:
        assert boss.get(path + quote(value)).status_code == 400, path


@pytest.mark.parametrize("value", SQLI)
def test_sqli_in_names_is_stored_literally(boss, admin_db, value):
    assert post(boss, "/admin/people", {"full_name": value, "kind": "guest"}, token_page="/").status_code == 303
    assert post(boss, "/admin/rooms", {"name": value}, token_page="/").status_code == 303
    assert admin_db.execute("SELECT full_name FROM persons").fetchone()["full_name"] == value
    assert admin_db.execute("SELECT count(*) AS n FROM rooms WHERE name = %s", (value,)).fetchone()["n"] == 1
    assert admin_db.execute("SELECT count(*) AS n FROM users").fetchone()["n"] == 1


def test_oversized_and_control_character_input(boss, admin_db):
    assert post(boss, "/admin/people", {"full_name": "x" * 10000, "kind": "guest"}, token_page="/").status_code == 400
    assert post(boss, "/admin/rooms", {"name": "x" * 10000}, token_page="/").status_code == 400
    form = {"username": "ad\x00min", "password": PW, "role": "employee", "person_id": ""}
    assert post(boss, "/admin/users", form, token_page="/").status_code == 400
    assert post(boss, "/admin/people", {"full_name": "a\x00b", "kind": "guest"}, token_page="/").status_code == 400
    assert boss.get("/history?page=99999999999").status_code == 400
    assert admin_db.execute("SELECT count(*) AS n FROM persons").fetchone()["n"] == 0


def test_nul_byte_in_login_is_a_failed_login(web, admin_db):
    add_user(admin_db, "alice", "employee")
    assert login(web, "ali\x00ce").status_code == 401


def test_body_over_16kb_is_refused(boss):
    token = csrf(boss.get("/").get_data(as_text=True))
    response = boss.post("/admin/people", data={"csrf_token": token, "full_name": "x" * 20000, "kind": "guest"})
    assert response.status_code == 413
    assert b"Request too large" in response.data


@pytest.mark.parametrize("path", ["/persons/99999999999999999999/visits", "/persons/9223372036854775808/visits",
                                  "/admin/users/99999999999999999999/role", "/admin/rooms/99999999999999999999/rename",
                                  "/persons/-1/visits", "/persons/abc/visits"])
def test_out_of_range_ids_in_urls_are_404(boss, path):
    if path.endswith("/visits"):
        assert boss.get(path).status_code == 404
    else:
        assert post(boss, path, {"role": "employee", "name": "x"}, token_page="/").status_code == 404
