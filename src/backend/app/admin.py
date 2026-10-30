"""Admin pages: users, people, rooms and audit log

Status codes: success 303, 
              invalid input 400
              conflict 409
              unknown id 404
              
Every POST writes one audit row.

"""
import psycopg
from flask import Blueprint, abort, flash, g, redirect, render_template, request

from . import db
from .audit import OUTCOMES, audit
from .auth import require_role
from .security import hash_password
from .validation import (ValidationError, check_new_password, clean_text, parse_choice, parse_date, parse_id,
                         parse_page, parse_username)

bp = Blueprint("admin", __name__, url_prefix="/admin")

ROLES = ("guest", "employee", "admin")
KINDS = ("guest", "employee")
PAGE_SIZE = 50


class Conflict(Exception):
    """The request is valid but clashes with existing data (409)."""


class Missing(Exception):
    """The id in the URL doesn't exist (404)."""


def fail(action, target, message, status, page):
    audit(action, "failure", target=target)
    flash(message, "error")
    return page(), status


def done(action, target, message, location):
    audit(action, "success", target=target)
    flash(message, "success")
    return redirect(location, 303)


# Users (FR-2) ---------------------------------

def users_page():
    users = db.fetch_all(
        "SELECT u.id, u.username, u.role, p.full_name AS person, "
        "CASE WHEN NOT u.is_active THEN 'Deactivated' "
        "WHEN u.locked_until > now() THEN 'Locked until ' || to_char(u.locked_until, 'HH24:MI') "
        "ELSE 'Active' END AS status "
        "FROM users u LEFT JOIN persons p ON p.id = u.person_id ORDER BY lower(u.username)")
    persons = db.fetch_all("SELECT p.id, p.full_name FROM persons p LEFT JOIN users u ON u.person_id = p.id "
                           "WHERE u.id IS NULL ORDER BY p.full_name, p.id")
    return render_template("admin/users.html", users=users, persons=persons)


@bp.get("/users")
@require_role("admin")
def users():
    return users_page()


@bp.post("/users")
@require_role("admin")
def create_user():
    target = None
    try:
        username = parse_username(request.form.get("username", ""))
        role = parse_choice(request.form.get("role", ""), ROLES, "role")
        target = f"{username} ({role})"
        password = check_new_password(request.form.get("password", ""))
        person_id = parse_id(request.form.get("person_id", ""), "person", required=False)
        if role == "guest" and person_id is None:
            raise ValidationError("Guests must be linked to a person.")
    except ValidationError as e:
        return fail("create_user", target, str(e), 400, users_page)

    password_hash = hash_password(password)  # slow on purpose, so done before taking any locks
    try:
        with db.transaction():
            db.execute("INSERT INTO users (username, password_hash, role, person_id) VALUES (%s, %s, %s, %s)",
                       (username, password_hash, role, person_id))
    except psycopg.errors.UniqueViolation as e:
        message = ("That person already has an account." if e.diag.constraint_name == "one_account_per_person"
                   else "That username is taken.")
        return fail("create_user", target, message, 409, users_page)
    except psycopg.errors.ForeignKeyViolation:
        return fail("create_user", target, "Choose a valid person.", 400, users_page)
    return done("create_user", target, "User created.", "/admin/users")


@bp.post("/users/<int(max=9223372036854775807):user_id>/role")
@require_role("admin")
def change_role(user_id):
    target = f"user {user_id}"
    try:
        new_role = parse_choice(request.form.get("role", ""), ROLES, "role")
    except ValidationError as e:
        return fail("change_role", target, str(e), 400, users_page)
    try:
        with db.transaction():
            u = db.fetch_one("SELECT id, username, role, person_id FROM users WHERE id = %s FOR UPDATE", (user_id,))
            if u is None:
                raise Missing
            target = f"{u['username']}: {u['role']} -> {new_role}"
            if u["id"] == g.user["id"]:
                raise Conflict("You can't change your own role.")  # so there is always at least one admin
            if new_role == "guest" and u["person_id"] is None:
                raise Conflict("Link a person first.")
            db.execute("UPDATE users SET role = %s WHERE id = %s", (new_role, user_id))
            db.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))  # new rights take effect at next login
    except Missing:
        audit("change_role", "failure", target=target)
        abort(404)
    except Conflict as e:
        return fail("change_role", target, str(e), 409, users_page)
    return done("change_role", target, "Role changed.", "/admin/users")


@bp.post("/users/<int(max=9223372036854775807):user_id>/deactivate")
@require_role("admin")
def deactivate_user(user_id):
    target = f"user {user_id}"
    try:
        with db.transaction():
            u = db.fetch_one("SELECT id, username FROM users WHERE id = %s FOR UPDATE", (user_id,))
            if u is None:
                raise Missing
            target = u["username"]
            if u["id"] == g.user["id"]:
                raise Conflict("You can't deactivate your own account.")
            db.execute("UPDATE users SET is_active = false WHERE id = %s", (user_id,))
            db.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))  # logged out everywhere, now
    except Missing:
        audit("deactivate_user", "failure", target=target)
        abort(404)
    except Conflict as e:
        return fail("deactivate_user", target, str(e), 409, users_page)
    return done("deactivate_user", target, "User deactivated.", "/admin/users")


# People ----------------------------------------------

def people_page():
    persons = db.fetch_all(
        "SELECT p.id, p.full_name, p.kind, u.username AS account, "
        "CASE WHEN NOT COALESCE(ps.in_gallery, false) THEN 'Outside' "
        "WHEN ps.room_id IS NULL THEN 'In gallery, no room' ELSE r.name END AS location "
        "FROM persons p LEFT JOIN users u ON u.person_id = p.id "
        "LEFT JOIN person_state ps ON ps.person_id = p.id LEFT JOIN rooms r ON r.id = ps.room_id "
        "ORDER BY p.full_name, p.id")
    return render_template("admin/people.html", persons=persons)


@bp.get("/people")
@require_role("admin")
def people():
    return people_page()


@bp.post("/people")
@require_role("admin")
def create_person():
    try:
        full_name = clean_text(request.form.get("full_name", ""), "name", 100)
        kind = parse_choice(request.form.get("kind", ""), KINDS, "type")
    except ValidationError as e:
        return fail("create_person", None, str(e), 400, people_page)
    with db.transaction():
        person_id = db.fetch_one("INSERT INTO persons (full_name, kind) VALUES (%s, %s) RETURNING id",
                                 (full_name, kind))["id"]
        db.execute("INSERT INTO person_state (person_id) VALUES (%s)", (person_id,))
    return done("create_person", f"person {person_id}: {full_name} ({kind})", "Person added.", "/admin/people")


# Rooms (FR-10) -----------------------------

def rooms_page():
    rooms = db.fetch_all("SELECT r.id, r.name, count(ps.person_id) AS count FROM rooms r "
                         "LEFT JOIN person_state ps ON ps.room_id = r.id GROUP BY r.id, r.name ORDER BY r.name")
    return render_template("admin/rooms.html", rooms=rooms)


@bp.get("/rooms")
@require_role("admin")
def rooms():
    return rooms_page()


@bp.post("/rooms")
@require_role("admin")
def create_room():
    try:
        name = clean_text(request.form.get("name", ""), "room name", 100)
    except ValidationError as e:
        return fail("create_room", None, str(e), 400, rooms_page)
    try:
        with db.transaction():
            db.execute("INSERT INTO rooms (name) VALUES (%s)", (name,))
    except psycopg.errors.UniqueViolation:
        return fail("create_room", name, "A room with that name already exists.", 409, rooms_page)
    return done("create_room", name, "Room added.", "/admin/rooms")


@bp.post("/rooms/<int(max=9223372036854775807):room_id>/rename")
@require_role("admin")
def rename_room(room_id):
    room = db.fetch_one("SELECT name FROM rooms WHERE id = %s", (room_id,))
    if room is None:
        audit("rename_room", "failure", target=f"room {room_id}")
        abort(404)
    try:
        name = clean_text(request.form.get("name", ""), "room name", 100)
    except ValidationError as e:
        return fail("rename_room", room["name"], str(e), 400, rooms_page)
    target = f"{room['name']} -> {name}"
    try:
        with db.transaction():
            db.execute("UPDATE rooms SET name = %s WHERE id = %s", (name, room_id))
    except psycopg.errors.UniqueViolation:
        return fail("rename_room", target, "A room with that name already exists.", 409, rooms_page)
    return done("rename_room", target, "Room renamed.", "/admin/rooms")


# Audit log (FR-11): read-only, no route writes to it ---------------

@bp.get("/audit")
@require_role("admin")
def audit_log():
    try:
        username = request.args.get("user", "")
        username = parse_username(username) if username else None
        outcome = request.args.get("outcome", "")
        outcome = parse_choice(outcome, OUTCOMES, "result") if outcome else None
        date_from = parse_date(request.args.get("from", ""), "from")
        page = parse_page(request.args.get("page", ""))
    except ValidationError as e:
        flash(str(e), "error")
        return render_template("admin/audit.html", entries=[], page=1, has_next=False, args={}), 400
    args = {k: str(v) for k, v in (("user", username), ("outcome", outcome), ("from", date_from)) if v is not None}
    entries = db.fetch_all(
        "SELECT to_char(a.at, 'YYYY-MM-DD HH24:MI:SS') AS at, u.username AS \"user\", a.action, a.target, "
        "a.outcome, a.ip "
        "FROM audit_logs a LEFT JOIN users u ON u.id = a.user_id "
        "WHERE (%s::text IS NULL OR lower(u.username) = lower(%s)) AND (%s::text IS NULL OR a.outcome = %s) "
        "AND (%s::date IS NULL OR a.at >= %s::date) "
        "ORDER BY a.at DESC, a.id DESC LIMIT %s OFFSET %s",
        (username, username, outcome, outcome, date_from, date_from, PAGE_SIZE + 1, (page - 1) * PAGE_SIZE),
    )
    return render_template("admin/audit.html", entries=entries[:PAGE_SIZE], page=page,
                           has_next=len(entries) > PAGE_SIZE, args=args)
