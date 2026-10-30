"""FR-7 to FR-9: dashboard, occupancy, history search and visit history."""
import re

import pytest
from helpers import add_event, add_person, add_user, login

from app import create_app, db


def rows(response):
    """Number of event rows in a page's table (the "no results" row has a colspan)."""
    return response.get_data(as_text=True).count("<tr><td>")


@pytest.fixture
def staff(web, admin_db):
    uid = add_user(admin_db, "staff", "employee")
    login(web, "staff")
    return uid


# Dashboard -------------------------------------------------------------------

def test_dashboard_counts_follow_the_role(app, admin_db):
    add_user(admin_db, "boss", "admin")
    guest = add_user(admin_db, "guest1", "guest")
    pid = add_person(admin_db, where=1)
    add_person(admin_db, where="gallery")
    admin_db.execute("INSERT INTO gallery_events (person_id, event_type, recorded_by) VALUES (%s, 'enter_gallery', %s)",
                     (pid, guest))
    admin_db.execute("INSERT INTO audit_logs (action, outcome) VALUES ('login_failed', 'failure')")

    boss = app.test_client()
    login(boss, "boss")
    page = boss.get("/").get_data(as_text=True)
    values = re.findall(r'<div class="value">(\d+)</div>', page)
    assert values == ["2", "4", "1", "1"]  # in gallery, rooms, events today, failed logins today

    visitor = app.test_client()
    login(visitor, "guest1")
    values = re.findall(r'<div class="value">(\d+)</div>', visitor.get("/").get_data(as_text=True))
    assert values == ["2", "4"]


# Occupancy (FR-7) ------------------------------------------------------------

def test_guest_sees_counts_but_no_names(web, admin_db):
    add_user(admin_db, "guest1", "guest")
    add_person(admin_db, name="Zebulon Quux", where=2)
    add_person(admin_db, name="Lobby Larry", where="gallery")
    login(web, "guest1")
    page = web.get("/occupancy").get_data(as_text=True)
    assert "Modern Art" in page and "Impressionism" in page
    assert "Zebulon Quux" not in page and "Lobby Larry" not in page
    assert "2 people in the gallery, 1 of them not in any room" in page
    assert '<div class="count">1</div>' in page


def test_staff_see_names_in_rooms(web, admin_db, staff):
    add_person(admin_db, name="Zebulon Quux", where=2)
    page = web.get("/occupancy").get_data(as_text=True)
    assert "<li>Zebulon Quux</li>" in page


# History search (FR-8) -------------------------------------------------------

def test_history_filters_alone_and_combined(web, admin_db, staff):
    ann, bob = add_person(admin_db, name="Ann"), add_person(admin_db, name="Bob")
    add_event(admin_db, ann, "enter_room", staff, room_id=1, at="2026-10-01 12:00")
    add_event(admin_db, ann, "enter_room", staff, room_id=2, at="2026-10-05 12:00")
    add_event(admin_db, bob, "enter_room", staff, room_id=1, at="2026-10-05 23:30")  # late evening, local time
    add_event(admin_db, bob, "enter_gallery", staff, at="2026-10-09 09:00")
    cases = {
        "": 4,
        f"person={ann}": 2,
        "room=1": 2,
        "from=2026-10-05": 3,
        "to=2026-10-05": 3,
        "from=2026-10-05&to=2026-10-05": 2,
        f"person={bob}&room=1&from=2026-10-05&to=2026-10-05": 1,
        "room=3": 0,
    }
    for query, expected in cases.items():
        response = web.get(f"/history?{query}")
        assert response.status_code == 200, query
        assert rows(response) == expected, query


def test_history_is_newest_first_with_ties_by_id(web, admin_db, staff):
    pid = add_person(admin_db, name="Ann")
    first = add_event(admin_db, pid, "enter_gallery", staff, at="2026-10-05 12:00")
    second = add_event(admin_db, pid, "leave_gallery", staff, at="2026-10-05 12:00")
    add_event(admin_db, pid, "enter_gallery", staff, at="2026-10-04 12:00")
    page = web.get("/history").get_data(as_text=True)
    order = re.findall(r"<td>(Entered gallery|Left gallery)</td>", page)
    assert order == ["Left gallery", "Entered gallery", "Entered gallery"]
    assert first < second


def test_history_pages_keep_the_filters(web, admin_db, staff):
    ann, bob = add_person(admin_db, name="Ann"), add_person(admin_db, name="Bob")
    admin_db.execute("INSERT INTO gallery_events (person_id, event_type, recorded_by, occurred_at) "
                     "SELECT %s, 'enter_gallery', %s, now() - make_interval(mins => n) FROM generate_series(1, 55) n",
                     (ann, staff))
    add_event(admin_db, bob, "enter_gallery", staff)
    first = web.get(f"/history?person={ann}")
    assert rows(first) == 50
    assert f'href="?person={ann}&amp;page=2"' in first.get_data(as_text=True)
    second = web.get(f"/history?person={ann}&page=2")
    assert rows(second) == 5
    page = second.get_data(as_text=True)
    assert f'href="?person={ann}&amp;page=1"' in page and "page=3" not in page


def test_history_form_keeps_selected_filters(web, admin_db, staff):
    pid = add_person(admin_db, name="Ann")
    page = web.get(f"/history?person={pid}&room=2&from=2026-10-01&to=2026-10-31").get_data(as_text=True)
    assert f'<option value="{pid}" selected>Ann</option>' in page
    assert '<option value="2" selected>Modern Art</option>' in page
    assert 'value="2026-10-01"' in page and 'value="2026-10-31"' in page


@pytest.mark.parametrize("query", ["from=2026-10-10&to=2026-10-01", "from=2026-02-30", "to=yesterday", "person=abc",
                                   "room=-1", "person=99999999999999999999", "page=0", "page=abc"])
def test_history_rejects_bad_filters(web, admin_db, staff, query):
    response = web.get(f"/history?{query}")
    assert response.status_code == 400
    assert rows(response) == 0


# Visit history (FR-9) --------------------------------------------------------

def test_staff_can_see_one_persons_visits(web, admin_db, staff):
    ann, bob = add_person(admin_db, name="Ann"), add_person(admin_db, name="Bob")
    add_event(admin_db, ann, "enter_gallery", staff)
    add_event(admin_db, bob, "enter_gallery", staff)
    response = web.get(f"/persons/{ann}/visits")
    assert response.status_code == 200
    assert "Visits: Ann" in response.get_data(as_text=True)
    assert rows(response) == 1


def test_unknown_person_visits_is_404(web, admin_db, staff):
    assert web.get("/persons/999/visits").status_code == 404
    assert web.get("/persons/99999999999999999999/visits").status_code == 404


def test_my_visits_shows_only_my_own(web, admin_db):
    me = add_person(admin_db, name="Me Myself")
    other = add_person(admin_db, name="Someone Else")
    uid = add_user(admin_db, "guest1", "guest", person_id=me)
    add_event(admin_db, me, "enter_room", uid, room_id=3)
    add_event(admin_db, other, "enter_room", uid, room_id=4)
    login(web, "guest1")
    for path in ["/me/visits", f"/me/visits?person={other}", f"/me/visits?person_id={other}"]:
        page = web.get(path).get_data(as_text=True)
        assert "Sculpture" in page and "Photography" not in page, path


def test_my_visits_for_account_without_a_person(web, admin_db):
    add_user(admin_db, "boss", "admin")
    login(web, "boss")
    response = web.get("/me/visits")
    assert response.status_code == 200
    assert "No visits recorded yet." in response.get_data(as_text=True)


# Time zone -------------------------------------------------------------------

@pytest.mark.parametrize("setting, expected", [("Europe/Berlin", "Europe/Berlin"), (None, "America/New_York"),
                                               ("UTC", "UTC"), ("x'; DROP TABLE users; --", "UTC")])
def test_database_session_uses_the_gallery_time_zone(app, monkeypatch, setting, expected):
    if setting is None:
        monkeypatch.delenv("APP_TIMEZONE", raising=False)
    else:
        monkeypatch.setenv("APP_TIMEZONE", setting)
    with app.app_context():
        assert db.fetch_one("SELECT current_setting('TimeZone') AS tz")["tz"] == expected
