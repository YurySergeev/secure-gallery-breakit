"""FR-2 (users), FR-10 (rooms), FR-11 (audit log) and people management, as an admin."""
import pytest
from helpers import PW, add_event, add_person, add_user, login, post


@pytest.fixture
def boss(web, admin_db):
    uid = add_user(admin_db, "boss", "admin")
    login(web, "boss")
    return uid


def send(web, path, **data):
    return post(web, path, data, token_page="/admin/users")


def count(admin_db, sql, params=()):
    return admin_db.execute(sql, params).fetchone()["n"]


def last_audit(admin_db):
    return admin_db.execute("SELECT action, outcome, target FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()


# Users (FR-2) ----------------------------------------------------------------

@pytest.mark.parametrize("role", ["guest", "employee", "admin"])
def test_create_user_of_each_role(app, web, admin_db, boss, role):
    pid = add_person(admin_db, name="New Person")
    response = send(web, "/admin/users", username="newbie", password=PW, role=role,
                    person_id=str(pid) if role == "guest" else "")
    assert response.status_code == 303
    row = admin_db.execute("SELECT role, password_hash FROM users WHERE username = 'newbie'").fetchone()
    assert row["role"] == role and row["password_hash"].startswith("$argon2id$")
    assert last_audit(admin_db) == {"action": "create_user", "outcome": "success", "target": f"newbie ({role})"}
    other = app.test_client()
    assert login(other, "newbie").status_code == 302  # the new account works


def test_users_page_lists_accounts_and_unlinked_people(web, admin_db, boss):
    linked = add_person(admin_db, name="Linked Lily")
    add_person(admin_db, name="Free Fred")
    add_user(admin_db, "lily", "guest", person_id=linked)
    add_user(admin_db, "gone", "employee", active=False)
    locked = add_user(admin_db, "locked", "employee")
    admin_db.execute("UPDATE users SET locked_until = now() + interval '10 minutes' WHERE id = %s", (locked,))
    page = web.get("/admin/users").get_data(as_text=True)
    assert "<td>Linked Lily</td>" in page and "<td>Deactivated</td>" in page and "Locked until " in page
    assert '<option value="%d">Free Fred</option>' % (linked + 1) in page
    assert f'<option value="{linked}">' not in page  # already has an account


@pytest.mark.parametrize("username", ["Bob", "bob", "BOB"])
def test_duplicate_username_ignoring_case_is_a_conflict(web, admin_db, boss, username):
    add_user(admin_db, "bob", "employee")
    response = send(web, "/admin/users", username=username, password=PW, role="employee", person_id="")
    assert response.status_code == 409
    assert b"That username is taken." in response.data
    assert last_audit(admin_db)["outcome"] == "failure"


@pytest.mark.parametrize("data", [
    {"password": "x" * 11},
    {"password": "x" * 129},
    {"role": "superadmin"},
    {"role": "guest"},           # a guest needs a person
    {"username": "a b"},
    {"username": "ab"},
    {"person_id": "abc"},
    {"person_id": "999"},        # no such person
])
def test_create_user_rejects_bad_input(web, admin_db, boss, data):
    form = {"username": "newbie", "password": PW, "role": "employee", "person_id": "", **data}
    response = send(web, "/admin/users", **form)
    assert response.status_code == 400
    assert count(admin_db, "SELECT count(*) AS n FROM users WHERE username = 'newbie'") == 0
    assert last_audit(admin_db)["action"] == "create_user"


def test_person_with_an_account_cannot_get_another(web, admin_db, boss):
    pid = add_person(admin_db)
    add_user(admin_db, "first", "guest", person_id=pid)
    response = send(web, "/admin/users", username="second", password=PW, role="guest", person_id=str(pid))
    assert response.status_code == 409
    assert b"That person already has an account." in response.data


def test_change_role_logs_the_user_out(app, web, admin_db, boss):
    uid = add_user(admin_db, "worker", "employee")
    victim = app.test_client()
    login(victim, "worker")
    assert victim.get("/history").status_code == 200
    response = send(web, f"/admin/users/{uid}/role", role="admin")
    assert response.status_code == 303
    assert admin_db.execute("SELECT role FROM users WHERE id = %s", (uid,)).fetchone()["role"] == "admin"
    assert victim.get("/").headers["Location"] == "/login"
    assert last_audit(admin_db) == {"action": "change_role", "outcome": "success", "target": "worker: employee -> admin"}


def test_demoting_to_guest_needs_a_person(web, admin_db, boss):
    uid = add_user(admin_db, "worker", "employee")
    assert send(web, f"/admin/users/{uid}/role", role="guest").status_code == 409
    pid = add_person(admin_db)
    admin_db.execute("UPDATE users SET person_id = %s WHERE id = %s", (pid, uid))
    assert send(web, f"/admin/users/{uid}/role", role="guest").status_code == 303


def test_deactivate_logs_the_user_out_and_blocks_login(app, web, admin_db, boss):
    uid = add_user(admin_db, "worker", "employee")
    victim = app.test_client()
    login(victim, "worker")
    assert send(web, f"/admin/users/{uid}/deactivate").status_code == 303
    assert last_audit(admin_db) == {"action": "deactivate_user", "outcome": "success", "target": "worker"}
    assert victim.get("/").headers["Location"] == "/login"
    assert login(victim, "worker").status_code == 401


def test_admin_cannot_demote_or_deactivate_themselves(web, admin_db, boss):
    assert send(web, f"/admin/users/{boss}/role", role="employee").status_code == 409
    assert send(web, f"/admin/users/{boss}/deactivate").status_code == 409
    row = admin_db.execute("SELECT role, is_active FROM users WHERE id = %s", (boss,)).fetchone()
    assert row == {"role": "admin", "is_active": True}


def test_user_actions_on_unknown_ids_are_404(web, admin_db, boss):
    assert send(web, "/admin/users/999/role", role="employee").status_code == 404
    assert send(web, "/admin/users/999/deactivate").status_code == 404
    assert send(web, "/admin/users/99999999999999999999/role", role="employee").status_code == 404
    assert send(web, "/admin/users/1/role", role="superadmin").status_code == 400


# People ----------------------------------------------------------------------

def test_create_person_starts_outside(web, admin_db, boss):
    response = send(web, "/admin/people", full_name="  Ada Lovelace  ", kind="guest")
    assert response.status_code == 303
    row = admin_db.execute("SELECT p.full_name, p.kind, s.in_gallery, s.room_id FROM persons p "
                           "JOIN person_state s ON s.person_id = p.id").fetchone()
    assert row == {"full_name": "Ada Lovelace", "kind": "guest", "in_gallery": False, "room_id": None}
    assert last_audit(admin_db)["action"] == "create_person"


@pytest.mark.parametrize("data", [{"full_name": ""}, {"full_name": "x" * 101}, {"full_name": "a\nb"},
                                  {"kind": "admin"}, {"kind": ""}])
def test_create_person_rejects_bad_input(web, admin_db, boss, data):
    response = send(web, "/admin/people", **{"full_name": "Ada", "kind": "guest", **data})
    assert response.status_code == 400
    assert count(admin_db, "SELECT count(*) AS n FROM persons") == 0


def test_people_page_shows_account_and_location(web, admin_db, boss):
    add_person(admin_db, name="Out Olga")
    add_person(admin_db, name="Lobby Liam", where="gallery")
    in_room = add_person(admin_db, name="Room Rita", where=3)
    add_person(admin_db, name="No State Nora")
    admin_db.execute("DELETE FROM person_state WHERE person_id = %s", (in_room + 1,))
    add_user(admin_db, "rita", "guest", person_id=in_room)
    page = web.get("/admin/people").get_data(as_text=True)
    assert "<td>Out Olga</td>" in page and "<td>In gallery, no room</td>" in page
    assert "<td>rita</td>" in page and "<td>Sculpture</td>" in page
    assert page.count("<td>Outside</td>") == 2  # Olga, and Nora who has no state row


# Rooms (FR-10) ---------------------------------------------------------------

def test_create_and_rename_rooms(web, admin_db, boss):
    assert send(web, "/admin/rooms", name="Textiles").status_code == 303
    rid = admin_db.execute("SELECT id FROM rooms WHERE name = 'Textiles'").fetchone()["id"]
    assert send(web, f"/admin/rooms/{rid}/rename", name="Fabric Arts").status_code == 303
    assert last_audit(admin_db) == {"action": "rename_room", "outcome": "success", "target": "Textiles -> Fabric Arts"}
    assert "Fabric Arts" in web.get("/admin/rooms").get_data(as_text=True)


def test_room_names_must_be_unique(web, admin_db, boss):
    assert send(web, "/admin/rooms", name="Sculpture").status_code == 409
    assert send(web, "/admin/rooms/1/rename", name="Sculpture").status_code == 409
    assert send(web, "/admin/rooms/1/rename", name="Impressionism").status_code == 303  # its own name is fine


@pytest.mark.parametrize("name", ["", "   ", "x" * 101, "tab\there"])
def test_room_names_are_validated(web, admin_db, boss, name):
    assert send(web, "/admin/rooms", name=name).status_code == 400
    assert send(web, "/admin/rooms/1/rename", name=name).status_code == 400


def test_rooms_cannot_be_deleted(web, admin_db, boss):
    assert send(web, "/admin/rooms/999/rename", name="Nope").status_code == 404
    assert web.delete("/admin/rooms/1").status_code in (404, 405)
    assert send(web, "/admin/rooms/1/delete").status_code == 404
    assert count(admin_db, "SELECT count(*) AS n FROM rooms") == 4


def test_events_keep_their_room_after_a_rename(web, admin_db, boss):
    pid = add_person(admin_db, name="Ann")
    add_event(admin_db, pid, "enter_room", boss, room_id=1)
    send(web, "/admin/rooms/1/rename", name="French Impressionism")
    assert "French Impressionism" in web.get("/history").get_data(as_text=True)
    assert count(admin_db, "SELECT count(*) AS n FROM gallery_events WHERE room_id = 1") == 1


# Audit log (FR-11) -----------------------------------------------------------

def test_audit_log_is_newest_first_and_paged(web, admin_db, boss):
    admin_db.execute("INSERT INTO audit_logs (action, target, outcome, at) "
                     "SELECT 'access_denied', 'entry ' || n, 'denied', now() - make_interval(mins => n) "
                     "FROM generate_series(1, 60) n")
    first = web.get("/admin/audit?outcome=denied").get_data(as_text=True)
    assert first.count("<td>access_denied</td>") == 50
    assert first.index("<td>entry 1</td>") < first.index("<td>entry 2</td>")
    assert 'href="?outcome=denied&amp;page=2"' in first
    second = web.get("/admin/audit?outcome=denied&page=2").get_data(as_text=True)
    assert second.count("<td>access_denied</td>") == 10


def test_audit_log_filters(web, admin_db, boss):
    alice = add_user(admin_db, "Alice", "employee")
    admin_db.execute("INSERT INTO audit_logs (user_id, action, outcome, at) VALUES "
                     "(%s, 'login', 'success', now()), (%s, 'login_failed', 'failure', now()), "
                     "(%s, 'login', 'success', '2020-01-01')", (alice, alice, alice))
    page = web.get("/admin/audit?user=alice&outcome=success&from=2026-01-01").get_data(as_text=True)
    assert page.count("<td>login</td>") == 1 and "login_failed" not in page
    assert 'value="Alice"' not in page and 'value="alice"' in page and 'value="success" selected' in page


@pytest.mark.parametrize("query", ["user=a%20b", "outcome=maybe", "from=2026-13-01", "page=0"])
def test_audit_log_rejects_bad_filters(web, admin_db, boss, query):
    assert web.get(f"/admin/audit?{query}").status_code == 400


@pytest.mark.parametrize("path", ["/admin/users", "/admin/people", "/admin/rooms", "/admin/audit"])
def test_every_admin_page_renders(web, admin_db, boss, path):
    add_person(admin_db, where=1)
    response = web.get(path)
    assert response.status_code == 200
