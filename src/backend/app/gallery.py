"""Gallery pages: dashboard, occupancy, recording events, history (FR-3 to FR-9)."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request

from . import db
from .audit import audit
from .auth import require_role
from .validation import ValidationError, parse_choice, parse_date, parse_id, parse_page

bp = Blueprint("gallery", __name__)

EVENT_TYPES = ("enter_gallery", "leave_gallery", "enter_room", "leave_room")
ROOM_EVENTS = ("enter_room", "leave_room")
PAGE_SIZE = 50

# One row per event, as the event tables in the templates expect
EVENT_ROWS = (
    "SELECT e.id, to_char(e.occurred_at, 'YYYY-MM-DD HH24:MI') AS occurred_at, p.full_name AS person, "
    "e.event_type, r.name AS room, u.username AS recorded_by "
    "FROM gallery_events e JOIN persons p ON p.id = e.person_id "
    "LEFT JOIN rooms r ON r.id = e.room_id JOIN users u ON u.id = e.recorded_by "
)


class Rejected(Exception):
    """The event doesn't fit the person's current state (or the person or room doesn't exist)."""


def check_transition(event_type: str, state: dict, room_id: int | None) -> None:
    """FR-4/FR-5: a person is outside, in the gallery with no room, or in exactly one room."""
    in_gallery, current_room = state["in_gallery"], state["room_id"]
    if event_type == "enter_gallery":
        if in_gallery:
            raise Rejected("Already inside the gallery.")
    elif event_type == "leave_gallery":
        if not in_gallery:
            raise Rejected("Not in the gallery.")
        if current_room is not None:
            raise Rejected("Leave the room first.")
    elif event_type == "enter_room":
        if not in_gallery:
            raise Rejected("Enter the gallery first.")
        if current_room is not None:
            raise Rejected("Already in a room; leave it first.")
    elif event_type == "leave_room":
        if current_room != room_id:
            raise Rejected("Not in that room.")


def next_state(event_type: str, room_id: int | None) -> tuple[bool, int | None]:
    return {
        "enter_gallery": (True, None),
        "leave_gallery": (False, None),
        "enter_room": (True, room_id),
        "leave_room": (True, None),
    }[event_type]


def render_record_page():
    persons = db.fetch_all("SELECT id, full_name, kind FROM persons ORDER BY full_name, id")
    rooms = db.fetch_all("SELECT id, name FROM rooms ORDER BY name")
    recent = db.fetch_all(EVENT_ROWS + "ORDER BY e.occurred_at DESC, e.id DESC LIMIT 10")
    return render_template("record_event.html", persons=persons, rooms=rooms, recent=recent)


@bp.get("/")
@require_role("guest", "employee", "admin")
def dashboard():
    role = g.user["role"]
    summary = {
        "in_gallery": db.fetch_one("SELECT count(*) AS n FROM person_state WHERE in_gallery")["n"],
        "rooms": db.fetch_one("SELECT count(*) AS n FROM rooms")["n"],
        "events_today": 0,
        "failed_logins_today": 0,
    }
    if role in ("employee", "admin"):
        summary["events_today"] = db.fetch_one(
            "SELECT count(*) AS n FROM gallery_events WHERE occurred_at >= date_trunc('day', now())")["n"]
    if role == "admin":
        summary["failed_logins_today"] = db.fetch_one(
            "SELECT count(*) AS n FROM audit_logs WHERE action IN ('login_failed', 'login_locked') "
            "AND at >= date_trunc('day', now())")["n"]
    return render_template("dashboard.html", summary=summary)


@bp.get("/occupancy")
@require_role("guest", "employee", "admin")
def occupancy():
    totals = db.fetch_one("SELECT count(*) FILTER (WHERE in_gallery) AS in_gallery, "
                          "count(*) FILTER (WHERE in_gallery AND room_id IS NULL) AS in_lobby FROM person_state")
    rooms = db.fetch_all("SELECT r.id, r.name, count(ps.person_id) AS count FROM rooms r "
                         "LEFT JOIN person_state ps ON ps.room_id = r.id GROUP BY r.id, r.name ORDER BY r.name")
    for room in rooms:
        room["people"] = []
    # FR-7: guests see counts only, so for them the names are never even queried
    if g.user["role"] in ("employee", "admin"):
        by_id = {room["id"]: room for room in rooms}
        for row in db.fetch_all("SELECT ps.room_id, p.full_name FROM person_state ps "
                                "JOIN persons p ON p.id = ps.person_id WHERE ps.room_id IS NOT NULL "
                                "ORDER BY p.full_name"):
            by_id[row["room_id"]]["people"].append(row["full_name"])
    return render_template("occupancy.html", in_gallery=totals["in_gallery"], in_lobby=totals["in_lobby"],
                           rooms=rooms)


def search_events(person_id, room_id, date_from, date_to, page):
    """FR-8: newest first, 50 per page. Returns (rows, has_next)."""
    rows = db.fetch_all(
        EVENT_ROWS +
        "WHERE (%s::bigint IS NULL OR e.person_id = %s) AND (%s::bigint IS NULL OR e.room_id = %s) "
        "AND (%s::date IS NULL OR e.occurred_at >= %s::date) AND (%s::date IS NULL OR e.occurred_at < %s::date + 1) "
        "ORDER BY e.occurred_at DESC, e.id DESC LIMIT %s OFFSET %s",
        (person_id, person_id, room_id, room_id, date_from, date_from, date_to, date_to,
         PAGE_SIZE + 1, (page - 1) * PAGE_SIZE),
    )
    return rows[:PAGE_SIZE], len(rows) > PAGE_SIZE


def render_history(events, page, has_next, args, heading=None, status=200):
    persons = db.fetch_all("SELECT id, full_name FROM persons ORDER BY full_name, id")
    rooms = db.fetch_all("SELECT id, name FROM rooms ORDER BY name")
    return render_template("history.html", heading=heading, persons=persons, rooms=rooms, events=events,
                           page=page, has_next=has_next, args=args), status


@bp.get("/history")
@require_role("employee", "admin")
def history():
    try:
        person_id = parse_id(request.args.get("person", ""), "person", required=False)
        room_id = parse_id(request.args.get("room", ""), "room", required=False)
        date_from = parse_date(request.args.get("from", ""), "from")
        date_to = parse_date(request.args.get("to", ""), "to")
        page = parse_page(request.args.get("page", ""))
        if date_from and date_to and date_from > date_to:
            raise ValidationError("The from date must be on or before the to date.")
    except ValidationError as e:
        flash(str(e), "error")
        return render_history([], 1, False, {}, status=400)
    # the validated filters, as strings, for the form and the paging links
    args = {k: str(v) for k, v in (("person", person_id), ("room", room_id), ("from", date_from), ("to", date_to))
            if v is not None}
    events, has_next = search_events(person_id, room_id, date_from, date_to, page)
    return render_history(events, page, has_next, args)


@bp.get("/persons/<int(max=9223372036854775807):person_id>/visits")
@require_role("employee", "admin")
def person_visits(person_id):
    person = db.fetch_one("SELECT full_name FROM persons WHERE id = %s", (person_id,))
    if person is None:
        abort(404)
    heading = f"Visits: {person['full_name']}"
    try:
        page = parse_page(request.args.get("page", ""))
    except ValidationError as e:
        flash(str(e), "error")
        return render_history([], 1, False, {}, heading=heading, status=400)
    events, has_next = search_events(person_id, None, None, None, page)
    return render_history(events, page, has_next, {}, heading=heading)


@bp.get("/me/visits")
@require_role("guest", "employee", "admin")
def my_visits():
    # SR-4: always the logged-in user's own person; no query argument can change it
    person_id = g.user["person_id"]
    visits = []
    if person_id is not None:
        visits = db.fetch_all(
            "SELECT to_char(e.occurred_at, 'YYYY-MM-DD HH24:MI') AS occurred_at, e.event_type, r.name AS room "
            "FROM gallery_events e LEFT JOIN rooms r ON r.id = e.room_id WHERE e.person_id = %s "
            "ORDER BY e.occurred_at DESC, e.id DESC LIMIT 200",
            (person_id,),
        )
    return render_template("my_visits.html", visits=visits)


@bp.get("/events/new")
@require_role("employee", "admin")
def record_event_page():
    return render_record_page()


@bp.post("/events/new")
@require_role("employee", "admin")
def record_event():
    try:
        person_id = parse_id(request.form.get("person_id", ""), "person")
        event_type = parse_choice(request.form.get("event_type", ""), EVENT_TYPES, "event")
        raw_room = request.form.get("room_id", "")
        needs_room = event_type in ROOM_EVENTS
        room_id = parse_id(raw_room, "room") if needs_room else None
        if not needs_room and raw_room != "":
            raise ValidationError("Room is only used for room events.")
    except ValidationError as e:
        flash(str(e), "error")
        return render_record_page(), 400

    target = f"person {person_id}: {event_type} {room_id or ''}".strip()
    try:
        # SR-10: the row lock makes check-then-write atomic; a second request for the same person
        # waits here until the first one commits, then sees the new state
        with db.transaction():
            # people created without a state row start outside
            db.execute("INSERT INTO person_state (person_id) SELECT id FROM persons WHERE id = %s "
                       "ON CONFLICT (person_id) DO NOTHING", (person_id,))
            state = db.fetch_one("SELECT in_gallery, room_id FROM person_state WHERE person_id = %s FOR UPDATE",
                                 (person_id,))
            if state is None:
                raise Rejected("That person doesn't exist.")
            if needs_room and db.fetch_one("SELECT 1 AS ok FROM rooms WHERE id = %s", (room_id,)) is None:
                raise Rejected("That room doesn't exist.")
            check_transition(event_type, state, room_id)
            # occurred_at is set by the database and recorded_by comes from the session, never from the form
            db.execute("INSERT INTO gallery_events (person_id, event_type, room_id, recorded_by) "
                       "VALUES (%s, %s, %s, %s)", (person_id, event_type, room_id, g.user["id"]))
            db.execute("UPDATE person_state SET in_gallery = %s, room_id = %s WHERE person_id = %s",
                       (*next_state(event_type, room_id), person_id))
    except Rejected as e:
        audit("record_event", "failure", target=target)
        flash(str(e), "error")
        return render_record_page(), 409
    audit("record_event", "success", target=target)
    flash("Event recorded.", "success")
    return redirect("/events/new", 303)
