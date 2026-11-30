"""SR-7: account lockout after 5 failures and a per-IP rate limit on POST /login."""
import pytest
from helpers import add_user, csrf, login

from app import auth
from app.extensions import limiter

GENERIC = b"Username or password is incorrect."


@pytest.fixture
def verify_calls(monkeypatch):
    """Counts Argon2 checks made by login(), which is what decides the response time."""
    calls = []
    real = auth.verify_password

    def counting(stored, password):
        calls.append(stored)
        return real(stored, password)

    monkeypatch.setattr(auth, "verify_password", counting)
    return calls


@pytest.mark.parametrize("case", ["unknown", "wrong_password", "locked", "locked_and_inactive"])
def test_every_failed_login_runs_one_password_check(web, admin_db, verify_calls, case):
    # Breakit issue #1: a locked account skipped the check and answered about 3.5x faster than an unknown name
    if case != "unknown":
        add_user(admin_db, "alice", "employee", active=case != "locked_and_inactive")
    if case.startswith("locked"):
        admin_db.execute("UPDATE users SET locked_until = now() + interval '15 minutes'")
    username = "nobody" if case == "unknown" else "alice"
    assert login(web, username, "wrong password!").status_code == 401
    assert len(verify_calls) == 1


def test_five_failures_lock_the_account(web, admin_db):
    add_user(admin_db, "alice", "employee")
    for _ in range(5):
        assert login(web, "alice", "wrong password!").status_code == 401
    locked = admin_db.execute("SELECT locked_until > now() AS locked FROM users").fetchone()["locked"]
    assert locked
    response = login(web, "alice")  # the right password is refused while locked
    assert response.status_code == 401
    assert GENERIC in response.data and b"locked" not in response.data.lower()
    actions = [r["action"] for r in admin_db.execute("SELECT action FROM audit_logs ORDER BY id").fetchall()]
    assert actions == ["login_failed"] * 4 + ["login_locked", "login_locked"]


def test_lock_expires(web, admin_db):
    add_user(admin_db, "alice", "employee")
    for _ in range(5):
        login(web, "alice", "wrong password!")
    admin_db.execute("UPDATE users SET locked_until = now() - interval '1 second'")
    assert login(web, "alice").status_code == 302


def test_success_resets_the_failure_count(web, admin_db):
    add_user(admin_db, "alice", "employee")
    for _ in range(4):
        login(web, "alice", "wrong password!")
    login(web, "alice")
    assert admin_db.execute("SELECT failed_logins FROM users").fetchone()["failed_logins"] == 0


def test_deactivated_account_counts_toward_lockout(web, admin_db):
    add_user(admin_db, "olduser", "employee", active=False)
    login(web, "olduser")
    assert admin_db.execute("SELECT failed_logins FROM users").fetchone()["failed_logins"] == 1


def test_login_posts_are_rate_limited(app, admin_db):
    app.config["LOGIN_RATE_LIMIT"] = "10 per minute"
    limiter.reset()
    web = app.test_client()
    token = csrf(web.get("/login").get_data(as_text=True))
    codes = [web.post("/login", data={"csrf_token": token, "username": f"user{i}", "password": "x" * 12}).status_code
             for i in range(11)]
    assert codes == [401] * 10 + [429]
    assert web.get("/login").status_code == 200  # only POST is limited
    assert admin_db.execute("SELECT count(*) AS n FROM audit_logs WHERE action = 'rate_limited'").fetchone()["n"] == 1


def audit_counts(admin_db):
    rows = admin_db.execute("SELECT action, count(*) AS n FROM audit_logs GROUP BY action").fetchall()
    return {r["action"]: r["n"] for r in rows}


def test_login_posts_without_a_csrf_token_count_toward_the_limit(app, admin_db):
    # Breakit issue #2: the CSRF check ran before the limit, so tokenless POSTs were never limited
    app.config["LOGIN_RATE_LIMIT"] = "10 per minute"
    limiter.reset()
    web = app.test_client()
    codes = [web.post("/login", data={"username": "x", "password": "y"}).status_code for _ in range(11)]
    assert codes == [400] * 10 + [429]


def test_anonymous_flood_writes_a_bounded_number_of_audit_rows(app, admin_db):
    # Breakit issue #2: every rejected request used to write an audit row, with no limit
    app.config["LOGIN_RATE_LIMIT"] = "10 per minute"
    limiter.reset()
    web = app.test_client()
    for _ in range(30):
        web.post("/login", data={"username": "x", "password": "y"})
    assert audit_counts(admin_db) == {"csrf_rejected": 10, "rate_limited": 1}
