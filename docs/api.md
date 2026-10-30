# API Endpoints

[Back to README](../README.md)

Secure Gallery is a server-rendered web app: every endpoint returns an HTML page or a redirect, and every change is an HTML form `POST`. There is no JSON API

## How requests work

- **Base URL:** `http://127.0.0.1:8000` (the web container is published on localhost only).
- **Logging in:** `POST /login` sets the `sg_session` cookie (`HttpOnly`, `SameSite=Lax`, `Secure` unless `COOKIE_SECURE=false`). The server keeps only its SHA-256 hash. Every other route needs this cookie.
- **CSRF:** every `POST` needs a `csrf_token` form field. Get it from the hidden `<input name="csrf_token">` in any page's form (logged-in pages all have one in the logout form), and send back the `sg_flask` cookie from the same page, because the token is tied to it.
- **Form bodies:** `application/x-www-form-urlencoded`, at most 16 KB. Only the fields listed below are read; any others are ignored.
- **Ids in URLs** are positive integers. Anything else including huge numbers, gives 404 before the database is queried.
- **Script clients:** `curl` sends `Secure` cookies to `http://127.0.0.1`, but Python's `requests` / `http.cookiejar` does not. Set `COOKIE_SECURE=false` in `.env` (then `docker compose up -d`) for such clients over plain http.

## Status codes

| Code | When |
| --- | --- |
| 200 | Page shown |
| 302 | Not logged in: redirect to `/login` (and after a successful login, redirect to `/`) |
| 303 | A `POST` succeeded: redirect to the page to show next |
| 400 | Invalid input or a missing/invalid CSRF token |
| 401 | Login failed. The message is always "Username or password is incorrect." |
| 403 | Logged in, but the role may not use this route (logged in the audit log as `access_denied`) |
| 404 | No such route, or the id in the URL doesn't exist |
| 405 | Wrong method, e.g. `GET /logout` |
| 409 | Valid input that conflicts with the current data: an impossible gallery move, a duplicate username or room name, changing your own account |
| 413 | Request body over 16 KB |
| 429 | More than `LOGIN_RATE_LIMIT` (default 10 per minute) login attempts from one IP |
| 500 | Unexpected error. Generic page only, no details |

Error pages are plain HTML with a title and one sentence; they never include stack traces, SQL or input values.

## Public routes (no login)

| Method | Path | Inputs | Success | Errors |
| --- | --- | --- | --- | --- |
| GET | `/login` | none | 200 login form; 302 to `/` if already logged in | none |
| POST | `/login` | `username` (case-insensitive), `password`, `csrf_token`. A username outside 3–32 of `A-Z a-z 0-9 . _ -` or a password over 128 chars is simply a failed login | 302 to `/`, sets `sg_session` | 400 CSRF, 401 failed login (wrong password, unknown, locked or deactivated: all the same), 429 rate limit |
| GET | `/health-flag` | none | 200 `ok` (text/plain) | 503 `unavailable` if the database can't be reached |
| GET | `/static/<path>` | none | 200 file (CSS) | 404 |

An account locks for 15 minutes after 5 failed logins in a row. While locked, even the right password gets 401.

## Routes for every logged-in role (guest, employee, admin)

| Method | Path | Inputs | Success | Errors |
| --- | --- | --- | --- | --- |
| POST | `/logout` | `csrf_token` | 303 to `/login`, ends the session on the server and clears the cookie | 400 CSRF, 405 on GET |
| GET | `/` | none | 200 dashboard: people in the gallery and number of rooms; employees and admins also see events today; admins also see failed logins today | none |
| GET | `/occupancy` | none | 200 counts for the gallery and each room. Employees and admins also see the names in each room; guests never do | none |
| GET | `/me/visits` | none (query arguments are ignored) | 200 the last 200 events of the person linked to the logged-in account, newest first. Empty if the account has no person | none |

## Routes for employees and admins

| Method | Path | Inputs | Success | Errors |
| --- | --- | --- | --- | --- |
| GET | `/events/new` | none | 200 event form with people, rooms and the 10 latest events | 403 guest |
| POST | `/events/new` | `person_id` (id), `event_type` (`enter_gallery`, `leave_gallery`, `enter_room`, `leave_room`), `room_id` (id, required for room events and must be empty otherwise), `csrf_token` | 303 to `/events/new`; event saved with the server's time and the logged-in user | 400 invalid input, 403 guest, 409 move not allowed or unknown person/room |
| GET | `/history` | query: `person` (id), `room` (id), `from`, `to` (`YYYY-MM-DD`, years 2000–2100, in `APP_TIMEZONE`), `page` (1–10000); all optional | 200 matching events, newest first, 50 per page; paging links keep the filters | 400 invalid filter or `from` after `to`, 403 guest |
| GET | `/persons/<person_id>/visits` | query: `page` | 200 that person's events, 50 per page | 400 bad page, 403 guest (even for their own id; guests use `/me/visits`), 404 unknown person |

**Gallery moves** (`POST /events/new`). A person is outside, in the gallery with no room, or in exactly one room:

| Event | Allowed when | Rejected (409) with |
| --- | --- | --- |
| `enter_gallery` | outside | "Already inside the gallery." |
| `leave_gallery` | in the gallery, in no room | "Not in the gallery." / "Leave the room first." |
| `enter_room` | in the gallery, in no room | "Enter the gallery first." / "Already in a room; leave it first." |
| `leave_room` | in that room | "Not in that room." |

The check and the save happen in one transaction that locks the person's row, so two simultaneous requests can't both succeed.

## Admin routes

| Method | Path | Inputs | Success | Errors |
| --- | --- | --- | --- | --- |
| GET | `/admin/users` | none | 200 all accounts with role, linked person and status (Active, Deactivated, Locked until HH:MM), and the form to create one | 403 |
| POST | `/admin/users` | `username` (3–32 of `A-Z a-z 0-9 . _ -`), `password` (12–128 chars), `role` (`guest`, `employee`, `admin`), `person_id` (id or empty; required for guests), `csrf_token` | 303 to `/admin/users` | 400 invalid input, unknown person, or a guest with no person; 403; 409 username taken (ignoring case) or person already has an account |
| POST | `/admin/users/<user_id>/role` | `role`, `csrf_token` | 303; that user's sessions end at once | 400 bad role, 403, 404 unknown user, 409 own account, or guest without a linked person |
| POST | `/admin/users/<user_id>/deactivate` | `csrf_token` | 303; that user's sessions end at once and they can't log in | 403, 404 unknown user, 409 own account |
| GET | `/admin/people` | none | 200 every person with type, account and current location | 403 |
| POST | `/admin/people` | `full_name` (1–100 chars after trimming, no control characters), `kind` (`guest`, `employee`), `csrf_token` | 303 to `/admin/people`; the person starts outside | 400 invalid input, 403 |
| GET | `/admin/rooms` | none | 200 rooms with how many people are in each | 403 |
| POST | `/admin/rooms` | `name` (1–100 chars after trimming, no control characters), `csrf_token` | 303 to `/admin/rooms` | 400 invalid input, 403, 409 name already used |
| POST | `/admin/rooms/<room_id>/rename` | `name`, `csrf_token` | 303; past events show the new name | 400 invalid input, 403, 404 unknown room, 409 name already used |
| GET | `/admin/audit` | query: `user` (username, case-insensitive), `outcome` (`success`, `failure`, `denied`), `from` (`YYYY-MM-DD`), `page`; all optional | 200 audit entries, newest first, 50 per page; paging links keep the filters | 400 invalid filter, 403 |

Rooms can't be deleted and there is no route that changes or deletes audit entries. Every admin `POST` writes one audit entry, whether it succeeds or fails.

## Command line

| Command | What it does |
| --- | --- |
| `docker compose exec web flask create-admin` | Creates an admin account. Prompts for the username and (hidden, twice) the password; there are no default accounts |
