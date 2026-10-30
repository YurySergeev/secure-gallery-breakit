"""SR-10: two staff members recording events for the same person at the same moment.

Without the row lock both requests would see "in the gallery, no room" and both would be accepted,
leaving two enter_room events and a state that matches only one of them.
"""
import threading

from helpers import add_person, add_user, csrf, login

ROUNDS = 20


def test_concurrent_enter_room_accepts_exactly_one(app, admin_db):
    add_user(admin_db, "staff", "employee")
    pid = add_person(admin_db, where="gallery")
    clients = [app.test_client(), app.test_client()]
    for c in clients:
        login(c, "staff")

    for _ in range(ROUNDS):
        admin_db.execute("UPDATE person_state SET in_gallery = true, room_id = NULL WHERE person_id = %s", (pid,))
        before = admin_db.execute("SELECT count(*) AS n FROM gallery_events").fetchone()["n"]
        tokens = [csrf(c.get("/events/new").get_data(as_text=True)) for c in clients]
        barrier = threading.Barrier(2)
        results = {}

        def enter(i):
            barrier.wait()
            data = {"csrf_token": tokens[i], "person_id": str(pid), "event_type": "enter_room", "room_id": str(i + 1)}
            results[i] = clients[i].post("/events/new", data=data).status_code

        threads = [threading.Thread(target=enter, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert sorted(results.values()) == [303, 409]
        new = admin_db.execute("SELECT room_id FROM gallery_events WHERE id > %s", (before,)).fetchall()
        assert len(new) == 1
        winner = next(i for i, code in results.items() if code == 303)
        assert new[0]["room_id"] == winner + 1
        current = admin_db.execute("SELECT room_id FROM person_state WHERE person_id = %s", (pid,)).fetchone()
        assert current["room_id"] == winner + 1
