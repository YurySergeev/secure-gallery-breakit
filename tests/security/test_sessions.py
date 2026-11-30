"""SR-5: server-side sessions with idle and absolute timeouts; old or forged tokens don't work."""
import pytest
from helpers import PW, add_user, csrf, login, post


@pytest.fixture
def alice(web, admin_db):
    uid = add_user(admin_db, "alice", "employee")
    login(web, "alice")
    return uid


def test_old_cookie_is_useless_after_logout(web, alice):
    token = web.get_cookie("sg_session").value
    post(web, "/logout", {}, token_page="/")
    web.set_cookie("sg_session", token)
    assert web.get("/").headers["Location"] == "/login"


def test_each_login_gets_a_new_token(app, admin_db):
    add_user(admin_db, "alice", "employee")
    first, second = app.test_client(), app.test_client()
    login(first, "alice")
    login(second, "alice")
    assert first.get_cookie("sg_session").value != second.get_cookie("sg_session").value
    assert first.get("/").status_code == 200 and second.get("/").status_code == 200


@pytest.mark.parametrize("column, age", [("last_seen_at", "31 minutes"), ("created_at", "9 hours")])
def test_expired_sessions_are_refused(web, admin_db, alice, column, age):
    admin_db.execute(f"UPDATE sessions SET {column} = now() - interval '{age}'")  # test-only constants
    response = web.get("/")
    assert response.headers["Location"] == "/login"
    assert web.get_cookie("sg_session") is None  # the dead cookie is cleared


def test_activity_keeps_the_session_alive(web, admin_db, alice):
    admin_db.execute("UPDATE sessions SET last_seen_at = now() - interval '29 minutes'")
    assert web.get("/").status_code == 200
    fresh = admin_db.execute("SELECT last_seen_at > now() - interval '1 minute' AS ok FROM sessions").fetchone()
    assert fresh["ok"]


def test_cookie_planted_before_login_is_replaced(web, admin_db):
    add_user(admin_db, "alice", "employee")
    web.set_cookie("sg_session", "attacker-chosen-value")
    assert web.get("/").headers["Location"] == "/login"
    login(web, "alice")
    assert web.get_cookie("sg_session").value != "attacker-chosen-value"
    assert web.get("/").status_code == 200


@pytest.mark.parametrize("second_user", ["bob", "alice"])
def test_logging_in_again_ends_the_previous_session(app, web, admin_db, alice, second_user):
    # Breakit issue #3: on a shared computer, the first user's session stayed valid after the second login
    add_user(admin_db, "bob", "employee")
    old_token = web.get_cookie("sg_session").value
    token = csrf(web.get("/").get_data(as_text=True))  # GET /login redirects while logged in
    response = web.post("/login", data={"csrf_token": token, "username": second_user, "password": PW})
    assert response.status_code == 302
    assert web.get("/").status_code == 200  # the new login works
    replay = app.test_client()
    replay.set_cookie("sg_session", old_token)
    assert replay.get("/").headers["Location"] == "/login"
    assert admin_db.execute("SELECT count(*) AS n FROM sessions").fetchone()["n"] == 1


def test_failed_login_keeps_the_current_session(web, admin_db, alice):
    token = csrf(web.get("/").get_data(as_text=True))
    assert web.post("/login", data={"csrf_token": token, "username": "alice", "password": "wrong password!"}).status_code == 401
    assert web.get("/").status_code == 200


def test_deleted_session_logs_the_user_out(web, admin_db, alice):
    admin_db.execute("DELETE FROM sessions")
    assert web.get("/").headers["Location"] == "/login"


def test_deactivated_user_is_logged_out_immediately(web, admin_db, alice):
    admin_db.execute("UPDATE users SET is_active = false")
    assert web.get("/").headers["Location"] == "/login"


@pytest.mark.parametrize("value", ["x" * 1000, "", "'; DROP TABLE sessions; --"])
def test_garbage_cookie_is_treated_as_logged_out(web, value):
    web.set_cookie("sg_session", value)
    response = web.get("/")
    assert response.status_code == 302 and response.headers["Location"] == "/login"
