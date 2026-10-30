"""FR-1: log in and out; SR-3: default-deny; SR-11: login events are audited."""
import hashlib

import pytest
from helpers import PW, add_user, login, post

GENERIC = b"Username or password is incorrect."


def set_cookie_header(response, name):
    return next(h for h in response.headers.getlist("Set-Cookie") if h.startswith(name + "="))


def test_login_sets_a_hardened_session_cookie(web, admin_db):
    add_user(admin_db, "alice", "employee")
    response = login(web, "alice")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    header = set_cookie_header(response, "sg_session")
    assert "HttpOnly" in header and "Secure" in header and "SameSite=Lax" in header


def test_only_the_token_hash_is_stored(web, admin_db):
    add_user(admin_db, "alice", "employee")
    login(web, "alice")
    token = web.get_cookie("sg_session").value
    stored = admin_db.execute("SELECT token_hash FROM sessions").fetchone()["token_hash"]
    assert stored == hashlib.sha256(token.encode()).hexdigest()
    assert admin_db.execute("SELECT count(*) AS n FROM sessions WHERE token_hash = %s", (token,)).fetchone()["n"] == 0


def test_username_is_case_insensitive(web, admin_db):
    add_user(admin_db, "Alice", "employee")
    assert login(web, "alice").status_code == 302


def test_dashboard_shows_the_logged_in_user(web, admin_db):
    add_user(admin_db, "alice", "guest")
    login(web, "alice")
    response = web.get("/")
    assert response.status_code == 200
    assert b"Welcome, alice" in response.data


def test_login_page_redirects_when_already_logged_in(web, admin_db):
    add_user(admin_db, "alice", "employee")
    login(web, "alice")
    assert web.get("/login").headers["Location"] == "/"


@pytest.mark.parametrize("case", ["wrong password", "unknown user", "deactivated", "bad format", "too long"])
def test_failed_logins_all_look_the_same(web, admin_db, case):
    add_user(admin_db, "alice", "employee")
    add_user(admin_db, "olduser", "employee", active=False)
    username, password = {
        "wrong password": ("alice", "not the password"),
        "unknown user": ("nobody", PW),
        "deactivated": ("olduser", PW),
        "bad format": ("a b", PW),
        "too long": ("alice", "x" * 129),
    }[case]
    response = login(web, username, password)
    assert response.status_code == 401
    assert GENERIC in response.data
    assert web.get_cookie("sg_session") is None


def test_logout_ends_the_session(web, admin_db):
    add_user(admin_db, "alice", "employee")
    login(web, "alice")
    response = post(web, "/logout", {}, token_page="/")
    assert response.status_code == 303
    assert response.headers["Location"] == "/login"
    assert web.get_cookie("sg_session") is None
    assert admin_db.execute("SELECT count(*) AS n FROM sessions").fetchone()["n"] == 0
    assert web.get("/").headers["Location"] == "/login"


def test_logout_is_post_only(web, admin_db):
    add_user(admin_db, "alice", "employee")
    login(web, "alice")
    assert web.get("/logout").status_code == 405


def test_public_endpoints_need_no_login(web):
    # SR-3: everything else redirects to /login
    assert web.get("/health-flag").status_code == 200
    assert web.get("/static/css/style.css").status_code == 200
    assert web.get("/login").status_code == 200
    response = web.get("/")
    assert response.status_code == 302 and response.headers["Location"] == "/login"


def test_login_events_are_audited_without_secrets(web, admin_db):
    # SR-11
    uid = add_user(admin_db, "alice", "employee")
    login(web, "alice", "wrong password here")
    login(web, "nobody", PW)
    login(web, "alice")
    post(web, "/logout", {}, token_page="/")
    rows = admin_db.execute("SELECT user_id, action, outcome, target, ip FROM audit_logs ORDER BY id").fetchall()
    assert [(r["action"], r["outcome"], r["user_id"]) for r in rows] == [
        ("login_failed", "failure", uid),
        ("login_failed", "failure", None),
        ("login", "success", uid),
        ("logout", "success", uid),
    ]
    assert all(r["ip"] for r in rows)
    assert all(r["target"] is None for r in rows)  # not even the unknown username
    leaked = admin_db.execute("SELECT count(*) AS n FROM audit_logs WHERE target ILIKE '%%horse%%' "
                              "OR target ILIKE '%%nobody%%'").fetchone()["n"]
    assert leaked == 0
