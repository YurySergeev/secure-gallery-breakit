# Functional Requirements

[Back to README](../README.md)

FR-1 to FR-11 define what the app must do. Each one says what must happen when a request is valid and what must be rejected, so each turns directly into a test in `tests/functional/`.

A person is always in one of three states: outside, in the gallery (in no room), or in exactly one room. People must enter the gallery before entering a room, leave a room before entering another one, and leave their room before leaving the gallery. Any other move, including a repeated or out-of-order event, is rejected and nothing is saved.

1. **Log in and out (all roles):** An active user with the correct username and password gets a new session and lands on their role's dashboard. Logging out ends the session on the server, so the old cookie stops working. A wrong password, an unknown username, or a deactivated or locked account all get the same message: "Username or password is incorrect."
2. **Manage users (admin):** The admin creates users with a unique username, a password that meets [SR-1](security-requirements.md) and exactly one role (guest, employee or admin), and links each guest to one person. The admin can change a user's role or deactivate a user, which ends all of that user's sessions right away. Duplicate usernames (ignoring case), unknown roles, weak passwords and non-admin callers (403) are rejected.
3. **Person enters the gallery (employee, admin):** Allowed only when the person is outside. The event is saved with the server's time and the recording user, and the person is now in the gallery with no room. Rejected if the person is already inside or doesn't exist, or if a guest tries it (403).
4. **Person leaves the gallery (employee, admin):** Allowed only when the person is in the gallery and not in a room. The person is now outside. Rejected if the person is outside or still in a room (they must leave the room first), or if a guest tries it (403).
5. **Person enters a room (employee, admin):** Allowed only when the person is in the gallery, not in any room, and the room exists. The event appears in history and the person's current room updates. Rejected if the person isn't in the gallery or is already in a room (even the same one), if the room doesn't exist, or if a guest tries it (403).
6. **Person leaves a room (employee, admin):** Allowed only when the person is in that room. The person is back in the gallery with no room. Rejected if the person isn't in that room, or if a guest tries it (403).
7. **View current occupancy (all roles):** Shows how many people are in the gallery and in each room. Employees and admins also see who is where; guests see counts only, never names. Users who aren't logged in are sent to the login page.
8. **Search history (employee, admin):** Events can be filtered by person, room and time range in any combination, sorted by time, 50 per page. Invalid dates and ranges whose start is after their end are rejected; guests get 403.
9. **Own visit history (all roles):** At `/me/visits`, users see only the events of the person linked to their own account, taken from the session; no person ID appears in the URL. A guest who asks for someone else's history, for example at `/persons/<id>/visits`, gets 403.
10. **Manage rooms (admin):** The admin creates and renames rooms, and room names must be unique. Rooms are never deleted, so past events keep their room. Duplicate names and non-admin callers (403) are rejected.
11. **Read the audit log (admin):** The admin sees audit entries (time, user, action, target, result, IP), newest first, in pages. Guests and employees get 403, and no page can edit or delete audit entries.
