# Secure Gallery

A secure web application that tracks guests and employees as they enter and leave an art gallery and its rooms. Built for the Build It, Break It, Fix It (BIBIFI) project in CS 43401 Secure Programming, Fall 2026.

## Purpose

Secure Gallery records people entering and leaving an art gallery and its rooms, and reconstructs who is where at any moment. Employees record authorized events, guests see their own visit history, and administrators manage accounts, rooms and the audit trail. It implements the original BIBIFI `logappend` (record an event) and `logread` (query the state) as authenticated server-side operations backed by PostgreSQL. Only authenticated users get in, each role sees and changes only what it is allowed to, recorded history can't be put into an impossible state, and every security-relevant action leaves an audit record the application itself can't alter.

## Team #10

Yury Sergeev

## Documentation

| Document | What it covers |
| --- | --- |
| [Design document (PDF)](docs/design_document.pdf) | The Week 5 secure design document presented in class |
| [Technology stack](docs/tech-stack.md) | Each layer and the tool chosen for it |
| [Users and roles](docs/roles.md) | Guests, employees and admins; users vs. persons |
| [Functional requirements](docs/functional-requirements.md) | FR-1 to FR-11, each with accept/reject criteria |
| [Security requirements](docs/security-requirements.md) | SR-1 to SR-14 with measurable checks |
| [Threat model](docs/threat-model.md) | Threats T1 to T12 and their mitigations |
| [Architecture](docs/architecture.md) | Containers, connections and trust boundaries |
| [Data-flow diagrams](docs/data-flow-diagrams.md) | Level 0 and Level 1 DFDs with trust boundaries |
| [Database design (ERD)](docs/database.md) | Tables, relationships and database security rules |
| [API endpoints](docs/api.md) | Every route: method, roles, inputs, responses and status codes |
| [For the Break It team](for-breakIt-team/README.md) | Step-by-step setup of a clean app or one populated with demo data (`demo_data.py`), plus `session.sh`, curl helpers for scripting requests |

## Technology stack

Python 3.12, Flask 3.1, Jinja2 templates, PostgreSQL 16 through psycopg 3 (parameterized queries only), Argon2id password hashing (argon2-cffi), Flask-WTF (CSRF), Flask-Limiter (login rate limit), served by Gunicorn and run with Docker Compose. Tests use pytest and run in GitHub Actions. Details and the reason for each choice: [tech-stack.md](docs/tech-stack.md).

## Architecture

![Architecture](docs/diagrams/architecture.png)

Two containers on a private Compose network: `web` (Flask behind Gunicorn, running as a non-root user, published only on `127.0.0.1:8000`) and `db` (PostgreSQL 16 with no host port). Secrets come from `.env` at start-up. The app connects as the limited `gallery_app` database account. See [architecture.md](docs/architecture.md) and the [data-flow diagrams](docs/data-flow-diagrams.md).

```
src/backend/app/   __init__.py (app setup, error pages)  auth.py (login, sessions, access control)
                   gallery.py (events, occupancy, history)  admin.py (users, people, rooms, audit log)
                   security.py  validation.py  audit.py  db.py  cli.py  extensions.py
src/frontend/      templates/ (Jinja2, no JavaScript)  static/css/
database/          00-app-role.sh  schema.sql  seed.sql
tests/             functional/  security/
```

## Installation and running (deployment)

### Requirements

* Docker Desktop (Windows 10/11 with the WSL 2 engine, or macOS), or Docker Engine with the Compose plugin (Linux)
* Git
* A current Chrome, Edge or Firefox

### Quick setup on Windows

One script checks the tools, creates `.env` with random secrets (only if it's missing), builds and starts the containers, and runs the tests:

```
git clone https://github.com/YurySergeev/secure-gallery-breakit.git
cd secure-gallery-breakit
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
docker compose exec web flask create-admin
```

### Manual setup (any OS)

1. Clone the repository:
   ```
   git clone https://github.com/YurySergeev/secure-gallery-breakit.git
   cd secure-gallery-breakit
   ```
2. Copy the example environment file and fill in every value. `.env` is gitignored and must never be committed.
   ```
   cp .env.example .env
   ```
   Generate a random value for each of `POSTGRES_PASSWORD`, `APP_DB_PASSWORD` and `SECRET_KEY` (at least 32 characters; the app refuses to start otherwise):
   ```
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
3. Build and start the containers:
   ```
   docker compose up --build -d
   ```
4. Wait until http://127.0.0.1:8000/health-flag shows `ok`, then create the first admin. It prompts for the password; there are no default accounts.
   ```
   docker compose exec web flask create-admin
   ```
5. Open http://127.0.0.1:8000 and log in. As the admin, add people, rooms and accounts for employees and guests.

### Configuration (`.env`)

| Variable | Default | Meaning |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | required | Password of the database superuser (used only by the `db` container and the test runner) |
| `APP_DB_PASSWORD` | required | Password of the app's limited `gallery_app` database account |
| `SECRET_KEY` | required | Signs the Flask session cookie that holds the CSRF secret; 32+ characters |
| `COOKIE_SECURE` | `true` | Marks cookies `Secure`. Browsers and `curl` accept them on `http://127.0.0.1`; set `false` only for script clients such as Python `requests` over plain http |
| `LOGIN_RATE_LIMIT` | `10 per minute` | Login attempts allowed per IP address |
| `APP_TIMEZONE` | `America/New_York` | Time zone for displayed times and date filters |

### Updating, stopping and resetting

```
docker compose up --build -d     # rebuild and restart after a code change; data is kept
docker compose down              # stop; data is kept
docker compose down -v           # stop and DELETE the database (rebuilt from schema.sql and seed.sql at next start)
```

## Database setup

The `db` container sets itself up the first time it starts with an empty data volume, by running the scripts in `database/` in order:

1. `00-app-role.sh` creates the `gallery_app` login with `APP_DB_PASSWORD`.
2. `schema.sql` creates the tables, the rules that block impossible data (CHECK and UNIQUE constraints) and the grants. `gallery_app` may only `SELECT` and `INSERT` on `gallery_events` and `audit_logs`, so the app can't rewrite history or the audit log; only `sessions` allows `DELETE`.
3. `seed.sql` adds four rooms. People and accounts are created through the app, and the first admin with `flask create-admin`.

These scripts don't run again on later starts. To start over, run `docker compose down -v`, then `docker compose up -d`. Tables and rules: [database.md](docs/database.md).

## Roles

| Capability | Guest | Employee | Admin |
| --- | --- | --- | --- |
| Log in / log out | yes | yes | yes |
| See own visit history (`/me/visits`) | yes | yes | yes |
| See current occupancy | counts only | names + counts | names + counts |
| Record enter/leave events | no | yes | yes |
| Search all history, see any person's visits | no | yes | yes |
| Manage users, people and rooms | no | no | yes |
| Read the audit log | no | no | yes |

A *user* is a login account; a *person* is someone the gallery tracks. Every guest account is linked to exactly one person. Details: [roles.md](docs/roles.md).

## API endpoints

| Method | Path | Roles |
| --- | --- | --- |
| GET, POST | `/login` | public |
| GET | `/health-flag`, `/static/...` | public |
| POST | `/logout` | all |
| GET | `/`, `/occupancy`, `/me/visits` | all |
| GET, POST | `/events/new` | employee, admin |
| GET | `/history`, `/persons/<id>/visits` | employee, admin |
| GET, POST | `/admin/users`, `/admin/people`, `/admin/rooms` | admin |
| POST | `/admin/users/<id>/role`, `/admin/users/<id>/deactivate`, `/admin/rooms/<id>/rename` | admin |
| GET | `/admin/audit` | admin |

Inputs, responses and status codes for each route are in [api.md](docs/api.md).

## How to test

Run these from the repository folder with Docker running.

1. **Whole test suite** (functional and security tests, against a throwaway `gallery_test_*` database; your data is never touched). Expected: `262 passed`.
   ```
   docker compose --profile test run --rm tests
   ```
2. **One folder or file** (swap `tests/security` for any test path):
   ```
   docker compose --profile test run --rm tests sh -c "pip install -q --root-user-action=ignore -r src/backend/requirements-dev.txt && pytest -p no:cacheprovider -v tests/security"
   ```
3. **Everything, including the database security checks** (Windows; also sets up and starts the app). Expected: every line of the summary shows `[OK  ]`.
   ```
   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
   ```
4. **The running app answers** (use `curl.exe` in Windows PowerShell). Expected: `ok`.
   ```
   curl http://127.0.0.1:8000/health-flag
   ```

GitHub Actions runs the test suite and the database security checks on every push.

## Security controls

| Requirement | How it is enforced | Where |
| --- | --- | --- |
| SR-1 Password storage | Argon2id hashes only; 12 to 128 characters; the database rejects anything that isn't an Argon2id hash | `security.py`, `validation.py`, `schema.sql` |
| SR-2 SQL injection | Every query uses `%s` parameters; the helper refuses SQL whose placeholders don't match its values | `db.py` |
| SR-3 Access control | Default deny: every route except login, health check and static files needs a session, and every view declares its allowed roles | `auth.py` (`enforce_login`, `require_role`) |
| SR-4 Own records only | `/me/visits` takes the person from the session only; guests can't use `/persons/<id>/visits` or `/history` | `gallery.py` |
| SR-5 Sessions | 256-bit random token, only its SHA-256 hash stored; new token per login; 30 min idle and 8 h maximum; ended by logout, role change or deactivation | `security.py`, `auth.py`, `admin.py` |
| SR-6 CSRF | Every form has a CSRF token and every `POST` without a valid one is rejected (400, audited); no `GET` changes data | `extensions.py`, templates |
| SR-7 Brute force | 15-minute lock after 5 failures in a row; 10 login attempts per minute per IP | `auth.py`, `extensions.py` |
| SR-8 XSS and headers | Jinja2 autoescaping, no JavaScript or inline styles; strict CSP, `X-Frame-Options: DENY`, `nosniff`, `no-store` on pages | templates, `security.py` |
| SR-9 Input validation | Every value is checked for type, length and format against an allow-list; ids in URLs are bounded integers; bodies over 16 KB are refused | `validation.py`, `__init__.py` |
| SR-10 Gallery rules | Each event is checked and saved in one transaction that locks the person's row; times come from the database; impossible states are blocked by constraints too | `gallery.py`, `schema.sql` |
| SR-11 Audit log | Logins, logouts, changes, events, denied and rejected requests are logged with time, user, action, result and IP; no passwords or tokens; the app account can't update or delete entries | `audit.py`, `schema.sql` |
| SR-12 Error handling | Generic error pages for 400 to 500; no stack traces, SQL or input echoed | `__init__.py` |
| SR-13 Secrets | All secrets only in `.env` (gitignored); the app won't start without a 32+ character `SECRET_KEY`; no default accounts | `.env.example`, `__init__.py`, `cli.py` |
| SR-14 Least privilege | Limited `gallery_app` database account; web container runs as a non-root user; database has no host port; web is published on localhost only | `00-app-role.sh`, `schema.sql`, `Dockerfile`, `docker-compose.yml` |

## Known limitations

* **No TLS.** The app serves plain HTTP on `127.0.0.1:8000`. `Secure` cookies work only because browsers and `curl` treat localhost as a secure origin; a real deployment needs HTTPS in front of it.
* **Script clients over http** that follow strict cookie rules (Python `requests`) need `COOKIE_SECURE=false`.
* **One login rate limit for every client under Docker Desktop.** The limit is per IP address, and Docker shows every request from the host as its gateway address (`172.18.0.1`), so 10 login attempts a minute from anyone block logins for everyone until the minute is over. A real deployment needs a reverse proxy that passes the real client address, and a second limit per username.
* **Anyone can lock any account.** Five wrong passwords lock an account for 15 minutes, whoever sends them, so someone who knows a username can lock its owner out.
* **No unlock or reactivate button.** An admin can see that an account is locked or deactivated but can't undo it in the app; that needs SQL in the database container.


## Author

Yury Sergeev

## Acknowledgments & References

* [Build It, Break It, Fix It: Contesting Secure Development](https://arxiv.org/abs/1606.01881) (Ruef et al., CCS 2016), the contest this project follows
* [OWASP Code Review Guide](https://owasp.org/www-project-code-review-guide/), reference for the threat model
* README template by [DomPizzie](https://gist.github.com/DomPizzie/7a5ff55ffa9081f2de27c315f5018afc)
