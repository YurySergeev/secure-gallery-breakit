"""SR-3: admin pages are admin-only; SR-8: stored names are escaped; no mass assignment; audit log is append-only."""
import pathlib
import re

import pytest
from helpers import add_event, add_person, add_user, login, post

ADMIN_GETS = ["/admin/users", "/admin/people", "/admin/rooms", "/admin/audit"]
ADMIN_POSTS = [("/admin/users", {"username": "x_user", "password": "x" * 12, "role": "admin", "person_id": ""}),
               ("/admin/users/1/role", {"role": "admin"}),
               ("/admin/users/1/deactivate", {}),
               ("/admin/people", {"full_name": "X", "kind": "guest"}),
               ("/admin/rooms", {"name": "X"}),
               ("/admin/rooms/1/rename", {"name": "X"})]
APP_DIR = pathlib.Path(__file__).resolve().parents[2] / "src/backend/app"


@pytest.mark.parametrize("role", ["guest", "employee"])
def test_non_admins_are_denied_everywhere(web, admin_db, role, ):
    add_user(admin_db, "boss", "admin")
    add_user(admin_db, "someone", role)
    login(web, "someone")
    for path in ADMIN_GETS:
        assert web.get(path).status_code == 403, path
    for path, data in ADMIN_POSTS:
        assert post(web, path, data, token_page="/").status_code == 403, path
    denied = admin_db.execute("SELECT count(*) AS n FROM audit_logs WHERE action = 'access_denied'").fetchone()["n"]
    assert denied == len(ADMIN_GETS) + len(ADMIN_POSTS)
    # nothing changed
    assert admin_db.execute("SELECT count(*) AS n FROM users").fetchone()["n"] == 2
    assert admin_db.execute("SELECT role, is_active FROM users WHERE username = 'boss'").fetchone() == \
        {"role": "admin", "is_active": True}
    assert admin_db.execute("SELECT name FROM rooms WHERE id = 1").fetchone()["name"] == "Impressionism"


def test_admin_posts_need_a_csrf_token(web, admin_db):
    add_user(admin_db, "boss", "admin")
    login(web, "boss")
    for path, data in ADMIN_POSTS:
        assert web.post(path, data=data).status_code == 400, path


def test_create_person_ignores_extra_fields(web, admin_db):
    # mass assignment: only full_name and kind are read
    boss = add_user(admin_db, "boss", "admin")
    login(web, "boss")
    data = {"full_name": "Plain Person", "kind": "guest", "role": "admin", "is_active": "false", "id": "1",
            "user_id": str(boss), "in_gallery": "true"}
    assert post(web, "/admin/people", data, token_page="/").status_code == 303
    assert admin_db.execute("SELECT count(*) AS n FROM users").fetchone()["n"] == 1
    assert admin_db.execute("SELECT is_active, role FROM users").fetchone() == {"is_active": True, "role": "admin"}
    person = admin_db.execute("SELECT p.id, s.in_gallery FROM persons p JOIN person_state s ON s.person_id = p.id "
                              "WHERE full_name = 'Plain Person'").fetchone()
    assert person["in_gallery"] is False


def test_script_in_names_is_escaped_everywhere(web, admin_db):
    boss = add_user(admin_db, "boss", "admin")
    pid = add_person(admin_db, name="<script>alert(1)</script>", where=1)
    add_event(admin_db, pid, "enter_room", boss, room_id=1)
    admin_db.execute("UPDATE rooms SET name = '<img src=x onerror=alert(1)>' WHERE id = 2")
    login(web, "boss")
    for path in ["/admin/people", "/admin/users", "/admin/rooms", "/occupancy", "/history", "/events/new",
                 f"/persons/{pid}/visits"]:
        page = web.get(path).get_data(as_text=True)
        assert "<script>alert(1)" not in page and "<img src=x" not in page, path
        assert "&lt;script&gt;" in page or "&lt;img" in page, path


def test_app_code_only_inserts_and_selects_audit_logs():
    # FR-11: the log is append-only in the code as well as in the database GRANTs
    writes = re.compile(r"(UPDATE|DELETE\s+FROM|TRUNCATE|DROP\s+TABLE|ALTER\s+TABLE)\s+(ONLY\s+)?audit_logs", re.I)
    sources = {path.name: path.read_text(encoding="utf-8") for path in APP_DIR.glob("*.py")}
    assert "INSERT INTO audit_logs" in sources["audit.py"]
    for name, text in sources.items():
        assert not writes.search(text), name
