"""SR-6: every POST needs a valid CSRF token tied to the browser's session."""
import pytest
from helpers import PW, add_user, csrf, login


def audit_actions(admin_db):
    return admin_db.execute("SELECT action, user_id FROM audit_logs WHERE action = 'csrf_rejected'").fetchall()


@pytest.mark.parametrize("token", [None, "", "forged-token"])
def test_login_without_valid_token_is_rejected(web, admin_db, token):
    add_user(admin_db, "alice", "employee")
    web.get("/login")
    data = {"username": "alice", "password": PW}
    if token is not None:
        data["csrf_token"] = token
    response = web.post("/login", data=data)
    assert response.status_code == 400
    assert b"Your form expired" in response.data
    assert web.get_cookie("sg_session") is None
    assert len(audit_actions(admin_db)) == 1


def test_logout_without_token_is_rejected_and_audited_with_the_user(web, admin_db):
    uid = add_user(admin_db, "alice", "employee")
    login(web, "alice")
    assert web.post("/logout").status_code == 400
    assert web.get("/").status_code == 200  # still logged in
    assert audit_actions(admin_db) == [{"action": "csrf_rejected", "user_id": uid}]


def test_token_from_another_browser_is_rejected(app, admin_db):
    add_user(admin_db, "alice", "employee")
    attacker, victim = app.test_client(), app.test_client()
    stolen = csrf(attacker.get("/login").get_data(as_text=True))
    victim.get("/login")
    response = victim.post("/login", data={"csrf_token": stolen, "username": "alice", "password": PW})
    assert response.status_code == 400
