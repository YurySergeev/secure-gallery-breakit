"""Fills a fresh Secure Gallery database with demo data, so there is something to look at and attack.

    docker compose cp for-breakIt-team/demo_data.py web:/tmp/demo_data.py
    docker compose exec web python /tmp/demo_data.py

Adds 2 rooms (6 in total), 40 people, two weeks of visits (about 750 events), a matching audit log, the
current occupancy (several people in every room, a few in the gallery with no room) and 9 demo accounts
covering every role and status. It asks for one password for all demo accounts (12 to 128 characters);
press Enter to get a random one, which is printed at the end. Without a terminal, set DEMO_PASSWORD:

    docker compose exec -T -e DEMO_PASSWORD=your-demo-password web python /tmp/demo_data.py

It runs as the app's own limited database account and uses the app's own gallery rules, so every event
sequence is one the app itself would accept. It refuses to run if the database already has people;
start from a fresh database with `docker compose down -v` and `docker compose up -d`.
"""
import getpass
import os
import random
import secrets
import sys
from datetime import timedelta

# the app's code: /srv/backend inside the web container, src/backend in a checkout
for candidate in ("/srv/backend", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "backend")):
    if os.path.isdir(os.path.join(candidate, "app")):
        sys.path.insert(0, candidate)
        break

from app import create_app, db  # noqa: E402
from app.gallery import check_transition, next_state  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.validation import ValidationError, check_new_password  # noqa: E402

RNG = random.Random(2026)  # the same data every time
NEW_ROOMS = ["Renaissance", "Contemporary"]
GUESTS = [
    "Olivia Bennett", "Liam Carter", "Noah Patel", "Emma Schultz", "Ava Morales", "Ethan Brooks", "Mia Nguyen",
    "Lucas Romero", "Sophia Kowalski", "Mason Reed", "Isabella Rossi", "Logan Hayes", "Amelia Okafor",
    "James Whitaker", "Harper Lindqvist", "Benjamin Cho", "Evelyn Dubois", "Henry Adeyemi", "Abigail Moreau",
    "Alexander Ivanov", "Emily Tanaka", "Daniel Fischer", "Ella Fitzgerald-Ross", "Jack Murphy", "Grace Kim",
    "Samuel Haddad", "Chloe Martin", "David Silva", "Zoë Ångström", "Conor O'Brien", "Priya Raman", "Mateo Garcia",
]
EMPLOYEES = ["Ana Torres", "Ben Walsh", "Carmen Diaz", "Derek Holt", "Elena Petrova", "Farid Rahimi",
             "Gwen Larsen", "Hugo Lambert"]
IPS = ["172.18.0.1", "172.18.0.1", "172.18.0.1", "127.0.0.1"]


def minutes(low, high):
    return timedelta(minutes=RNG.randint(low, high))


def ask_password():
    password = os.environ.get("DEMO_PASSWORD")
    if password is None and sys.stdin.isatty():
        password = getpass.getpass("Password for all demo accounts (Enter = random): ")
        if password and password != getpass.getpass("Again: "):
            sys.exit("The passwords don't match.")
    if not password:
        return secrets.token_urlsafe(12), True
    try:
        return check_new_password(password), False
    except ValidationError as e:
        sys.exit(str(e))


def visit(start, rooms, n_rooms):
    """One finished visit: enter the gallery, go through n_rooms rooms one after another, leave."""
    t = start
    events = [(t, "enter_gallery", None)]
    for _ in range(n_rooms):
        room = RNG.choice(rooms)
        t += minutes(2, 12)
        events.append((t, "enter_room", room))
        t += minutes(8, 45)
        events.append((t, "leave_room", room))
    events.append((t + minutes(2, 10), "leave_gallery", None))
    return events


def shift(day, rooms):
    """An employee's working day: in at about 9, one or two rounds through the rooms, out at about 17."""
    events = [(day + timedelta(hours=9) + minutes(0, 30), "enter_gallery", None)]
    for k in range(RNG.randint(1, 2)):
        room = RNG.choice(rooms)
        t = day + timedelta(hours=10, minutes=150 * k) + minutes(0, 60)
        events += [(t, "enter_room", room), (t + minutes(10, 30), "leave_room", room)]
    events.append((day + timedelta(hours=17) + minutes(0, 45), "leave_gallery", None))
    return events


def still_inside(now, rooms, target):
    """Today's visit so far: entered 1 to 3 hours ago, maybe one room already done, now in `target` (None = no room)."""
    t = now - minutes(60, 180)
    events = [(t, "enter_gallery", None)]
    if RNG.random() < 0.5:
        room = RNG.choice(rooms)
        t += minutes(2, 12)
        events.append((t, "enter_room", room))
        t += minutes(8, 30)
        events.append((t, "leave_room", room))
    if target is not None:
        events.append((t + minutes(2, 10), "enter_room", target))
    return events


def main():
    password, generated = ask_password()
    app = create_app()
    with app.app_context():
        if db.fetch_one("SELECT count(*) AS n FROM persons")["n"]:
            sys.exit("The database already has people. Start from a fresh one: docker compose down -v, then up -d.")
        with db.transaction():
            summary = load(password)
    print_summary(summary, password if generated else None)


def load(password):
    now = db.fetch_one("SELECT date_trunc('minute', now())::timestamp AS now")["now"]  # local time (APP_TIMEZONE)
    today = now.replace(hour=0, minute=0)

    for name in NEW_ROOMS:
        db.execute("INSERT INTO rooms (name) VALUES (%s) ON CONFLICT (name) DO NOTHING", (name,))
    rooms = [r["id"] for r in db.fetch_all("SELECT id FROM rooms ORDER BY id")]

    def add_person(name, kind):
        return db.fetch_one("INSERT INTO persons (full_name, kind) VALUES (%s, %s) RETURNING id", (name, kind))["id"]

    guests = [add_person(n, "guest") for n in GUESTS]
    staff = [add_person(n, "employee") for n in EMPLOYEES]
    olivia, liam, noah, emma, locked_guest = guests[:5]
    ana, ben, old_staff = staff[:3]

    password_hash = hash_password(password)
    accounts = [  # username, role, person, active, locked
        ("admin.demo", "admin", None, True, False),
        ("staff.ana", "employee", ana, True, False),
        ("staff.ben", "employee", ben, True, False),
        ("old.staff", "employee", old_staff, False, False),
        ("guest.olivia", "guest", olivia, True, False),
        ("guest.liam", "guest", liam, True, False),
        ("guest.noah", "guest", noah, True, False),
        ("guest.emma", "guest", emma, True, False),
        ("locked.guest", "guest", locked_guest, True, True),
    ]
    uid = {}
    for username, role, person_id, active, locked in accounts:
        uid[username] = db.fetch_one(
            "INSERT INTO users (username, password_hash, role, person_id, is_active, locked_until) "
            "VALUES (%s, %s, %s, %s, %s, CASE WHEN %s THEN now() + interval '15 minutes' END) RETURNING id",
            (username, password_hash, role, person_id, active, locked),
        )["id"]

    # who is inside right now: several people in every room, a few in the gallery with no room
    inside = [olivia, liam, ana] + staff[3:6] + RNG.sample(guests[5:], 18)
    lobby = [liam] + RNG.sample([p for p in inside if p not in (olivia, liam)], 2)
    in_rooms = [p for p in inside if p not in lobby]
    RNG.shuffle(in_rooms)
    sizes = [2, 3, 3, 4, 4, 5][:len(rooms)]
    RNG.shuffle(sizes)
    where = {p: None for p in lobby}
    for room, size in zip(rooms, sizes):
        for p in in_rooms[:size]:
            where[p] = room
        in_rooms = in_rooms[size:]
    for p in in_rooms:  # only if there are more than 6 rooms' worth of people
        where[p] = RNG.choice(rooms)

    timeline = {p: [] for p in guests + staff}
    for p in guests:
        if p == emma:
            continue  # one account with no visits at all
        count = RNG.choice([0, 1, 1, 2, 2, 3, 4]) or (1 if p in (noah, locked_guest) else 0)
        for d in sorted(RNG.sample(range(1, 15), count), reverse=True):
            start = today - timedelta(days=d) + timedelta(hours=10) + minutes(0, 360)
            timeline[p] += visit(start, rooms, RNG.randint(1, 3))
    for p in staff:
        days = range(8, 15) if p == old_staff else range(1, 15)
        for d in sorted(RNG.sample(days, min(len(days), 8)), reverse=True):
            timeline[p] += shift(today - timedelta(days=d), rooms)
    for p in RNG.sample([g for g in guests[5:] if g not in where], 5):  # came and went earlier today
        timeline[p] += visit(now - minutes(200, 300), rooms, RNG.randint(1, 3))
    for p, target in where.items():
        timeline[p] += still_inside(now, rooms, target)

    # check every person's events against the app's own rules and work out where they end up
    for p, events in timeline.items():
        state = {"in_gallery": False, "room_id": None}
        for t, event_type, room in events:
            if t >= now:
                raise RuntimeError("generated an event in the future")
            check_transition(event_type, state, room)
            state["in_gallery"], state["room_id"] = next_state(event_type, room)
        db.execute("INSERT INTO person_state (person_id, in_gallery, room_id) VALUES (%s, %s, %s)",
                   (p, state["in_gallery"], state["room_id"]))

    recorders = [uid["staff.ana"], uid["staff.ben"], uid["admin.demo"]]
    events = sorted((t, p, e, r) for p, evs in timeline.items() for t, e, r in evs)
    audit = []
    for t, p, event_type, room in events:
        by = RNG.choice(recorders + ([uid["old.staff"]] if t < today - timedelta(days=7) else []))
        db.execute("INSERT INTO gallery_events (person_id, event_type, room_id, recorded_by, occurred_at) "
                   "VALUES (%s, %s, %s, %s, %s)", (p, event_type, room, by, t))
        audit.append((t, by, "record_event", f"person {p}: {event_type} {room or ''}".strip(), "success"))

    # the rest of a realistic audit trail
    setup = today - timedelta(days=15) + timedelta(hours=8)
    audit.append((setup, uid["admin.demo"], "login", None, "success"))
    for name in NEW_ROOMS:
        audit.append((setup + minutes(1, 5), uid["admin.demo"], "create_room", name, "success"))
    for p, name in zip(guests + staff, GUESTS + EMPLOYEES):
        kind = "guest" if p in guests else "employee"
        audit.append((setup + minutes(5, 50), uid["admin.demo"], "create_person", f"person {p}: {name} ({kind})", "success"))
    for username, role, *_ in accounts[1:]:
        audit.append((setup + minutes(50, 70), uid["admin.demo"], "create_user", f"{username} ({role})", "success"))
    for d in range(1, 15):
        for who in ("staff.ana", "staff.ben"):
            audit.append((today - timedelta(days=d) + timedelta(hours=8, minutes=50), uid[who], "login", None, "success"))
    audit += [
        (today - timedelta(days=7) + timedelta(hours=18), uid["admin.demo"], "deactivate_user", "old.staff", "success"),
        (today - timedelta(days=3) + timedelta(hours=11), None, "login_failed", None, "failure"),
        (today - timedelta(days=3) + timedelta(hours=11, minutes=1), None, "login_failed", None, "failure"),
        (today - timedelta(days=2) + timedelta(hours=14), uid["staff.ben"], "login_failed", None, "failure"),
        (today - timedelta(days=2) + timedelta(hours=15), uid["guest.olivia"], "access_denied", "/history", "denied"),
        (today - timedelta(days=1) + timedelta(hours=12), uid["staff.ana"], "record_event", f"person {noah}: leave_gallery", "failure"),
        (today - timedelta(days=1) + timedelta(hours=16), None, "csrf_rejected", "/login", "denied"),
        (now - minutes(40, 60), uid["guest.liam"], "access_denied", "/admin/users", "denied"),
        (now - minutes(20, 30), uid["old.staff"], "login_failed", None, "failure"),
    ]
    for i in range(5):
        audit.append((now - timedelta(minutes=10 - i), uid["locked.guest"],
                      "login_locked" if i == 4 else "login_failed", "locked after 5 failures" if i == 4 else None,
                      "failure"))
    for t, user_id, action, target, outcome in sorted(audit, key=lambda a: a[0]):
        db.execute("INSERT INTO audit_logs (at, user_id, action, target, outcome, ip) VALUES (%s, %s, %s, %s, %s, %s)",
                   (t, user_id, action, target, outcome, RNG.choice(IPS)))

    return {
        "rooms": len(rooms), "guests": len(guests), "employees": len(staff), "events": len(events),
        "audit": len(audit), "inside": len(where), "lobby": len(lobby), "accounts": accounts,
    }


def print_summary(s, password):
    print(f"\nDemo data loaded: {s['rooms']} rooms, {s['guests']} guests and {s['employees']} employees, "
          f"{s['events']} events over two weeks, {s['audit']} audit entries.")
    print(f"Inside now: {s['inside']} people, {s['lobby']} of them in the gallery with no room.\n")
    print(f"{'Username':<14} {'Role':<9} Notes")
    notes = {
        "admin.demo": "admin, no linked person",
        "staff.ana": "employee, in the gallery now",
        "staff.ben": "employee, outside",
        "old.staff": "DEACTIVATED, can't log in",
        "guest.olivia": "guest, in a room now",
        "guest.liam": "guest, in the gallery with no room",
        "guest.noah": "guest, outside, has past visits",
        "guest.emma": "guest, has never visited",
        "locked.guest": "LOCKED for 15 minutes after 5 failed logins",
    }
    for username, role, *_ in s["accounts"]:
        print(f"{username:<14} {role:<9} {notes[username]}")
    if password:
        print(f"\nPassword for every demo account: {password}")
        print("It is shown only this once.")
    else:
        print("\nAll demo accounts use the password you typed.")


if __name__ == "__main__":
    main()
