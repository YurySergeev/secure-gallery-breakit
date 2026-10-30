"""SR-11: audit rows are written through audit(), and the app's database role can't change them."""
import psycopg
import pytest

from app import db
from app.audit import audit


def test_audit_writes_row_with_ip(app, admin_db):
    with app.test_request_context("/somewhere", environ_base={"REMOTE_ADDR": "10.1.2.3"}):
        audit("access_denied", "denied", target="/admin/users")
        app.do_teardown_appcontext()
    row = admin_db.execute("SELECT user_id, action, target, outcome, ip FROM audit_logs").fetchone()
    assert row == {"user_id": None, "action": "access_denied", "target": "/admin/users", "outcome": "denied",
                   "ip": "10.1.2.3"}


def test_audit_target_has_no_line_breaks_and_is_capped(app, admin_db):
    with app.test_request_context("/"):
        audit("login_failed", "failure", target="forged\r\nline" + "x" * 300)
        app.do_teardown_appcontext()
    target = admin_db.execute("SELECT target FROM audit_logs").fetchone()["target"]
    assert "\n" not in target and "\r" not in target
    assert len(target) == 200


def test_audit_rejects_unknown_action():
    with pytest.raises(ValueError):
        audit("made_up", "success")


def test_app_connects_as_gallery_app(app):
    with app.app_context():
        assert db.fetch_one("SELECT current_user AS who")["who"] == "gallery_app"


@pytest.mark.parametrize("statement", ["UPDATE audit_logs SET outcome = 'success'", "DELETE FROM audit_logs",
                                       "DELETE FROM gallery_events", "UPDATE gallery_events SET room_id = NULL"])
def test_app_role_cannot_rewrite_history(app, statement):
    # SR-11/SR-14: enforced by the database GRANTs, not only by the code
    with app.app_context():
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with db.transaction():
                db.execute(statement)
