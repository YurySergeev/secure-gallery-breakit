"""FR-3 to FR-6: recording gallery events, with the state rules enforced on the server."""
import pytest
from helpers import add_person, add_user, login, post
from markupsafe import escape

OUTSIDE, LOBBY, ROOM1 = None, "gallery", 1


@pytest.fixture
def staff(web, admin_db):
    uid = add_user(admin_db, "staff", "employee")
    login(web, "staff")
    return uid


def record(web, person_id, event_type, room_id="", **extra):
    data = {"person_id": str(person_id), "event_type": event_type, "room_id": str(room_id), **extra}
    return post(web, "/events/new", data, token_page="/events/new")


def state(admin_db, person_id):
    row = admin_db.execute("SELECT in_gallery, room_id FROM person_state WHERE person_id = %s", (person_id,)).fetchone()
    return row["in_gallery"], row["room_id"]


def event_count(admin_db):
    return admin_db.execute("SELECT count(*) AS n FROM gallery_events").fetchone()["n"]


@pytest.mark.parametrize("start, event_type, room, expected", [
    (OUTSIDE, "enter_gallery", "", (True, None)),
    (LOBBY, "leave_gallery", "", (False, None)),
    (LOBBY, "enter_room", 2, (True, 2)),
    (ROOM1, "leave_room", 1, (True, None)),
])
def test_allowed_transitions(web, admin_db, staff, start, event_type, room, expected):
    pid = add_person(admin_db, where=start)
    response = record(web, pid, event_type, room)
    assert response.status_code == 303
    assert response.headers["Location"] == "/events/new"
    assert state(admin_db, pid) == expected
    row = admin_db.execute("SELECT person_id, event_type, room_id, recorded_by FROM gallery_events").fetchone()
    assert row == {"person_id": pid, "event_type": event_type, "room_id": room or None, "recorded_by": staff}
    assert b"Event recorded." in web.get("/events/new").data


@pytest.mark.parametrize("start, event_type, room, message", [
    (LOBBY, "enter_gallery", "", "Already inside the gallery."),
    (ROOM1, "enter_gallery", "", "Already inside the gallery."),
    (OUTSIDE, "leave_gallery", "", "Not in the gallery."),
    (ROOM1, "leave_gallery", "", "Leave the room first."),
    (OUTSIDE, "enter_room", 1, "Enter the gallery first."),
    (ROOM1, "enter_room", 1, "Already in a room; leave it first."),
    (ROOM1, "enter_room", 2, "Already in a room; leave it first."),
    (OUTSIDE, "leave_room", 1, "Not in that room."),
    (LOBBY, "leave_room", 1, "Not in that room."),
    (ROOM1, "leave_room", 2, "Not in that room."),
])
def test_rejected_transitions_change_nothing(web, admin_db, staff, start, event_type, room, message):
    pid = add_person(admin_db, where=start)
    before = state(admin_db, pid)
    response = record(web, pid, event_type, room)
    assert response.status_code == 409
    assert str(escape(message)).encode() in response.data
    assert state(admin_db, pid) == before
    assert event_count(admin_db) == 0
    audit = admin_db.execute("SELECT action, outcome FROM audit_logs WHERE action = 'record_event'").fetchone()
    assert audit == {"action": "record_event", "outcome": "failure"}


def test_unknown_person_or_room_is_a_conflict(web, admin_db, staff):
    pid = add_person(admin_db, where=LOBBY)
    assert record(web, 999, "enter_gallery").status_code == 409
    assert record(web, pid, "enter_room", 99).status_code == 409
    assert event_count(admin_db) == 0


@pytest.mark.parametrize("data", [
    {"event_type": "enter_room", "room_id": ""},
    {"event_type": "enter_gallery", "room_id": "1"},
    {"person_id": "abc"},
    {"person_id": "99999999999999999999"},
    {"person_id": "-1"},
    {"person_id": ""},
    {"event_type": "teleport"},
    {"event_type": ""},
    {"event_type": "enter_room", "room_id": "x"},
])
def test_invalid_input_is_a_bad_request(web, admin_db, staff, data):
    pid = add_person(admin_db, where=LOBBY)
    form = {"person_id": str(pid), "event_type": "enter_gallery", "room_id": "", **data}
    response = post(web, "/events/new", form, token_page="/events/new")
    assert response.status_code == 400
    assert event_count(admin_db) == 0


def test_a_full_visit_is_recorded_in_order(web, admin_db, staff):
    pid = add_person(admin_db)
    steps = [("enter_gallery", ""), ("enter_room", 1), ("leave_room", 1), ("enter_room", 2), ("leave_room", 2),
             ("leave_gallery", "")]
    for event_type, room in steps:
        assert record(web, pid, event_type, room).status_code == 303
    rows = admin_db.execute("SELECT event_type, room_id FROM gallery_events ORDER BY id").fetchall()
    assert [(r["event_type"], r["room_id"] or "") for r in rows] == steps
    assert state(admin_db, pid) == (False, None)


def test_time_and_recorder_come_from_the_server(web, admin_db, staff):
    other = add_user(admin_db, "other", "admin")
    pid = add_person(admin_db)
    record(web, pid, "enter_gallery", occurred_at="2000-01-01", recorded_by=str(other))
    row = admin_db.execute("SELECT occurred_at > now() - interval '1 minute' AS recent, recorded_by "
                           "FROM gallery_events").fetchone()
    assert row == {"recent": True, "recorded_by": staff}


def test_person_without_a_state_row_starts_outside(web, admin_db, staff):
    pid = admin_db.execute("INSERT INTO persons (full_name, kind) VALUES ('No State', 'guest') RETURNING id").fetchone()["id"]
    assert record(web, pid, "enter_gallery").status_code == 303
    assert state(admin_db, pid) == (True, None)


def test_page_lists_people_rooms_and_recent_events(web, admin_db, staff):
    pid = add_person(admin_db, name="Ada Lovelace")
    record(web, pid, "enter_gallery")
    page = web.get("/events/new").get_data(as_text=True)
    assert "Ada Lovelace" in page and "Impressionism" in page
    assert "Entered gallery" in page and "staff" in page


def test_success_is_audited(web, admin_db, staff):
    pid = add_person(admin_db)
    record(web, pid, "enter_gallery")
    row = admin_db.execute("SELECT user_id, outcome, target FROM audit_logs WHERE action = 'record_event'").fetchone()
    assert row == {"user_id": staff, "outcome": "success", "target": f"person {pid}: enter_gallery"}


def test_guests_cannot_record_events(web, admin_db):
    add_user(admin_db, "guest1", "guest")
    pid = add_person(admin_db)
    login(web, "guest1")
    assert web.get("/events/new").status_code == 403
    response = post(web, "/events/new", {"person_id": str(pid), "event_type": "enter_gallery"}, token_page="/")
    assert response.status_code == 403
    assert event_count(admin_db) == 0
    denied = admin_db.execute("SELECT count(*) AS n FROM audit_logs WHERE action = 'access_denied'").fetchone()["n"]
    assert denied == 2
