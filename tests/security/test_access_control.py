"""SR-3/SR-4: every page needs a login, and each role sees only what it may."""
import re

import pytest
from helpers import add_event, add_person, add_user, login

STAFF_ONLY = ["/history", "/events/new"]
EVERYONE = ["/", "/occupancy", "/me/visits"]


@pytest.mark.parametrize("path", EVERYONE + STAFF_ONLY + ["/persons/1/visits"])
def test_pages_need_a_login(web, path):
    response = web.get(path)
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


@pytest.mark.parametrize("role, path, allowed", [
    (role, path, path in EVERYONE or role != "guest")
    for role in ("guest", "employee", "admin") for path in EVERYONE + STAFF_ONLY
])
def test_role_matrix_for_read_pages(web, admin_db, role, path, allowed):
    add_user(admin_db, "someone", role)
    login(web, "someone")
    assert web.get(path).status_code == (200 if allowed else 403)


def test_guest_cannot_read_anyones_visits_by_id(web, admin_db):
    # SR-4: guests use /me/visits only, even for their own person id
    me = add_person(admin_db, name="Me")
    other = add_person(admin_db, name="Other")
    uid = add_user(admin_db, "guest1", "guest", person_id=me)
    add_event(admin_db, other, "enter_gallery", uid)
    login(web, "guest1")
    for pid in (other, me, 999):
        response = web.get(f"/persons/{pid}/visits")
        assert response.status_code == 403
        assert b"Other" not in response.data
    denied = admin_db.execute("SELECT count(*) AS n FROM audit_logs WHERE action = 'access_denied'").fetchone()["n"]
    assert denied == 3


def test_guest_history_search_is_denied_and_audited(web, admin_db):
    uid = add_user(admin_db, "guest1", "guest")
    login(web, "guest1")
    assert web.get("/history?person=1").status_code == 403
    row = admin_db.execute("SELECT user_id, target, outcome FROM audit_logs WHERE action = 'access_denied'").fetchone()
    assert row == {"user_id": uid, "target": "/history", "outcome": "denied"}


# Route inventory: every route in the app, checked against docs/roles.md ------

ALL = ("guest", "employee", "admin")
STAFF = ("employee", "admin")
PUBLIC = {"auth.login", "static", "health_flag"}
# Who may use each endpoint (docs/roles.md). A new route fails these tests until it is added here.
EXPECTED_ROLES = {
    "auth.logout": ALL,
    "gallery.dashboard": ALL,
    "gallery.occupancy": ALL,
    "gallery.my_visits": ALL,
    "gallery.record_event_page": STAFF,
    "gallery.record_event": STAFF,
    "gallery.history": STAFF,
    "gallery.person_visits": STAFF,
    "admin.users": ("admin",),
    "admin.create_user": ("admin",),
    "admin.change_role": ("admin",),
    "admin.deactivate_user": ("admin",),
    "admin.people": ("admin",),
    "admin.create_person": ("admin",),
    "admin.rooms": ("admin",),
    "admin.create_room": ("admin",),
    "admin.rename_room": ("admin",),
    "admin.audit_log": ("admin",),
}


def concrete(rule):
    """The rule's URL with every path variable set to 1."""
    return re.sub(r"<[^>]+>", "1", rule.rule)


def get_rules(app):
    return [r for r in app.url_map.iter_rules() if "GET" in r.methods and r.endpoint not in PUBLIC]


def test_every_endpoint_requires_a_role(client):
    app = client.application
    endpoints = {r.endpoint for r in app.url_map.iter_rules()} - PUBLIC
    assert endpoints == set(EXPECTED_ROLES)
    for endpoint in endpoints:
        view = app.view_functions[endpoint]
        assert getattr(view, "required_roles", None) == EXPECTED_ROLES[endpoint], endpoint


def test_every_path_variable_is_a_bounded_integer(client):
    # huge ids give 404 at routing, before any SQL runs
    for rule in client.application.url_map.iter_rules():
        for name, converter in rule._converters.items():
            if rule.endpoint == "static":
                continue
            assert type(converter).__name__ == "IntegerConverter", (rule.rule, name)
            assert converter.max == 2**63 - 1, rule.rule


def test_every_page_redirects_to_login_when_logged_out(client):
    rules = get_rules(client.application)
    assert rules
    for rule in rules:
        response = client.get(concrete(rule))
        assert response.status_code == 302, rule.rule
        assert response.headers["Location"] == "/login", rule.rule


@pytest.mark.parametrize("role", ALL)
def test_role_matrix_for_every_page(app, admin_db, role):
    web = app.test_client()
    add_user(admin_db, "someone", role)  # a guest also gets person 1, so /persons/1/visits exists
    if role != "guest":
        add_person(admin_db)
    login(web, "someone")
    for rule in get_rules(app):
        status = web.get(concrete(rule)).status_code
        expected = 200 if role in EXPECTED_ROLES[rule.endpoint] else 403
        assert status == expected, (role, rule.rule)
