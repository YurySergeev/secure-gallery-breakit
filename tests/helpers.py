"""Shared test helpers: arrange data through the superuser connection, drive the app like a browser."""
import re

from app.security import hash_password

PW = "correct horse battery staple"


def add_person(db, name="Guest One", kind="guest", where=None) -> int:
    """where: None = outside, "gallery" = inside with no room, an int = in that room."""
    pid = db.execute("INSERT INTO persons (full_name, kind) VALUES (%s, %s) RETURNING id", (name, kind)).fetchone()["id"]
    in_gallery = where is not None
    room_id = where if isinstance(where, int) else None
    db.execute("INSERT INTO person_state (person_id, in_gallery, room_id) VALUES (%s, %s, %s)",
               (pid, in_gallery, room_id))
    return pid


def add_user(db, username, role, password=PW, person_id=None, active=True) -> int:
    """Guests always get a person (the schema requires one)."""
    if role == "guest" and person_id is None:
        person_id = add_person(db, name=f"Person of {username}")
    return db.execute(
        "INSERT INTO users (username, password_hash, role, person_id, is_active) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (username, hash_password(password), role, person_id, active),
    ).fetchone()["id"]


def csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(client, username, password=PW):
    token = csrf(client.get("/login").get_data(as_text=True))
    return client.post("/login", data={"csrf_token": token, "username": username, "password": password})


def post(client, path, data, token_page="/occupancy"):
    """GET a page for a fresh CSRF token (every logged-in page has the logout form), then POST."""
    token = csrf(client.get(token_page).get_data(as_text=True))
    return client.post(path, data={**data, "csrf_token": token})


def add_event(db, person_id, event_type, recorded_by, room_id=None, at="2026-10-05 12:00") -> int:
    """Inserts an event row directly (no state change); `at` is read in the gallery's time zone."""
    return db.execute(
        "INSERT INTO gallery_events (person_id, event_type, room_id, recorded_by, occurred_at) "
        "VALUES (%s, %s, %s, %s, (%s::timestamp AT TIME ZONE 'America/New_York')) RETURNING id",
        (person_id, event_type, room_id, recorded_by, at),
    ).fetchone()["id"]
