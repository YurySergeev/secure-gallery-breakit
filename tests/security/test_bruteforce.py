"""SR-7: account lockout after 5 failures and a per-IP rate limit on POST /login."""
from helpers import add_user, csrf, login

from app.extensions import limiter

GENERIC = b"Username or password is incorrect."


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
