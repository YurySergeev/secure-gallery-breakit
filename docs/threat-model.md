# STRIDE Threat Model

[Back to README](../README.md)

The main threats to the app, grouped by STRIDE category. SR numbers point to the [security requirements](security-requirements.md).

## Spoofing

**T1 - Password guessing**
- **Component:** Login page
- **Attack:** An attacker tries thousands of passwords, or username and password pairs leaked from other sites.
- **Impact:** The attacker logs in as a real user, possibly an admin.
- **Mitigation:** The account locks for 15 minutes after 5 failed logins, the login page allows 10 attempts per minute per IP, and passwords are stored as slow Argon2id hashes (SR-1, SR-7).

**T2 - Session hijacking**
- **Component:** Session cookie
- **Attack:** An attacker steals a user's session cookie, or plants a known session ID before the user logs in.
- **Impact:** The attacker uses the app as that user without knowing the password.
- **Mitigation:** Every login gets a new random token, only its hash is stored, and sessions end after 30 minutes idle or 8 hours total (SR-5).

## Tampering

**T3 - SQL injection**
- **Component:** Search and forms
- **Attack:** An attacker types `' OR 1=1 --` into a search or login field to change the SQL query.
- **Impact:** The attacker reads or changes any data, including password hashes.
- **Mitigation:** Every query uses parameters, all input is validated, and the app's database account can't create or drop tables (SR-2, SR-9, SR-14).

**T4 - Impossible gallery state**
- **Component:** Event recording
- **Attack:** An employee double-submits "enter room", sends events out of order, or moves a person into a second room.
- **Impact:** Occupancy is wrong: a person shows up in two rooms, or leaves a gallery they never entered.
- **Mitigation:** The server checks every event against the gallery rules in one transaction that locks the person's record, and database constraints block impossible states (SR-10).

**T5 - Cross-site request forgery (CSRF)**
- **Component:** Admin forms
- **Attack:** A logged-in admin opens a malicious site that silently submits "make user X an admin" to the gallery app.
- **Impact:** The attacker gets admin rights without the admin noticing.
- **Mitigation:** Every POST needs a valid CSRF token, and GET requests never change data (SR-6).

## Repudiation

**T6 - Denying an action**
- **Component:** Event recording and admin changes
- **Attack:** An employee records a false event, or an admin changes a role, and later says they didn't.
- **Impact:** Nobody can prove who did what.
- **Mitigation:** Every login, change, event and denied request is logged with the user, time and IP. The app can add audit records but can't change or delete them (SR-11).

## Information disclosure

**T7 - Viewing someone else's visits (IDOR)**
- **Component:** Visit history pages
- **Attack:** A guest changes the ID in `/persons/5/visits` to `/persons/6/visits`.
- **Impact:** The guest sees where another visitor went and when.
- **Mitigation:** Guests only get their own history, taken from the session. Any other ID returns 403 (SR-3, SR-4).

**T8 - Revealing errors**
- **Component:** Error pages
- **Attack:** An attacker sends broken input to trigger an error.
- **Impact:** A stack trace or SQL error shows table names and versions, which makes other attacks easier.
- **Mitigation:** Debug mode is off, and every error shows a generic page (SR-12).

**T9 - Leaked secrets**
- **Component:** Git repository and containers
- **Attack:** The database password or secret key ends up in GitHub, and the repo is shared with another team during Break It.
- **Impact:** Anyone with the repo can log into the database or forge tokens.
- **Mitigation:** Secrets live only in the `.env` file, which is never committed, and the database can't be reached from outside Docker (SR-13, SR-14).

## Denial of service

**T10 - Flooding the app**
- **Component:** Login page and search
- **Attack:** An attacker sends thousands of login requests (each password check is slow on purpose), runs searches that return huge results, or fails 5 logins on purpose to lock someone out.
- **Impact:** The app slows down or stops for everyone, or a real user can't log in.
- **Mitigation:** Login attempts are rate limited, passwords are capped at 128 characters, search results come in pages of 50, and lockouts last only 15 minutes (SR-1, SR-7, FR-8).

## Elevation of privilege

**T11 - Reaching admin functions**
- **Component:** Admin pages (`/admin/*`)
- **Attack:** An employee types an admin URL directly, or adds `role=admin` to a form.
- **Impact:** The employee becomes an admin or changes other accounts.
- **Mitigation:** The server checks the role on every request and denies anything not allowed. Roles come from a fixed list (SR-3, SR-9).

**T12 - Stored XSS**
- **Component:** Pages that show person names
- **Attack:** A guest's name is saved as `<script>...</script>`, and it runs when an admin opens the list.
- **Impact:** The script acts in the admin's browser with the admin's rights.
- **Mitigation:** User text is always shown as plain text, security headers block untrusted scripts, and names are validated (SR-8, SR-9).
