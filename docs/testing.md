# Testing

[Back to README](../README.md)

Every way to test Secure Gallery, from the one-line full run to manual checks against the running app. Run the commands from the repo folder. Blocks marked `powershell` are for Windows PowerShell; the others work in PowerShell, Git Bash or a Linux/macOS shell.

## 1. Run everything (the usual way)

Docker must be running and `.env` must exist (see the [README](../README.md#installation-and-running-deployment)).

```
docker compose --profile test run --rm tests
```

This starts the `db` container if needed, installs the requirements in a throwaway `python:3.12-slim` container, and runs the whole pytest suite. The tests create their own `gallery_test_<random>` database inside `db` and drop it at the end, so the app's real `gallery` database is never touched. The tests log in to the database as `gallery_app`, the same limited account the app uses, so they also prove what that account can't do.

Expected: `249 passed`, no failures and no skips. It takes about a minute, plus `pip install` on each run.

Other ways to run everything:

```
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

`setup.ps1` builds and starts the app, checks `/health-flag`, runs the pytest suite (database tests skip there, because it runs without a database), and runs the database security checks. It ends with an OK/FAIL summary. GitHub Actions also runs the full suite and the database checks on every push and pull request (`.github/workflows/tests.yml`).

## 2. Run part of the suite in Docker

Replace the last part of this command with any pytest arguments:

```
docker compose --profile test run --rm tests sh -c "pip install -q --root-user-action=ignore -r src/backend/requirements-dev.txt && pytest -p no:cacheprovider -v tests/security"
```

| pytest arguments (in place of `-v tests/security`) | Runs |
| --- | --- |
| `-q tests/functional` | Functional tests only (FR-1 to FR-11) |
| `-q tests/security` | Security tests only (SR-1 to SR-14) |
| `-v tests/security/test_race.py` | One file, listing each test |
| `-v tests/functional/test_events.py::test_a_full_visit_is_recorded_in_order` | One test |
| `-v -k csrf` | Every test whose name contains `csrf` |
| `-v -k 'login and not rate'` | Name filters can be combined (single quotes, because the command is already in double quotes) |
| `-x -q` | Everything, stopping at the first failure |
| `-q -rs` | Everything, listing the reason for each skipped test |


## 3. Database security checks

These run the SQL checks directly against a throwaway PostgreSQL, without the app. Run them in PowerShell (Git Bash rewrites the `/tmp` paths). The password `scratch` is only for this throwaway database.

1. Start a throwaway database, then wait about 10 seconds:
   ```
   docker run --rm -d --name pgtest -e POSTGRES_PASSWORD=scratch postgres:16-alpine
   ```
2. Create the app's database account:
   ```
   docker exec pgtest psql -U postgres -c "CREATE ROLE gallery_app LOGIN PASSWORD 'scratch'"
   ```
3. Copy the files in:
   ```
   docker cp database/schema.sql pgtest:/tmp/schema.sql
   docker cp database/seed.sql pgtest:/tmp/seed.sql
   docker cp tests/security/schema_checks.sql pgtest:/tmp/checks.sql
   docker cp tests/security/db_report.sql pgtest:/tmp/report.sql
   ```
4. Load the schema and the seed data:
   ```
   docker exec pgtest psql -U postgres -v ON_ERROR_STOP=1 -f /tmp/schema.sql
   docker exec pgtest psql -U postgres -v ON_ERROR_STOP=1 -f /tmp/seed.sql
   ```
5. Run the checks and the report:
   ```
   docker exec pgtest psql -U postgres -q -f /tmp/checks.sql
   docker exec pgtest psql -U postgres -q -f /tmp/report.sql
   ```
6. Stop the database. It deletes itself:
   ```
   docker stop pgtest
   ```

| Step | Expected result |
| --- | --- |
| Load `schema.sql` | `CREATE TABLE`, `CREATE INDEX` and `GRANT` lines, no `ERROR` |
| Load `seed.sql` | `INSERT 0 4` |
| Checks | 15 lines with `PASS`, none with `FAIL` |
| Report | The app account can't change or delete `audit_logs` or `gallery_events`, and 17 rules are listed by name |

## 4. Checks against the running app

Start the app first (`docker compose up --build -d`). These use `curl.exe`, which ships with Windows 10/11. In Git Bash or Linux/macOS, write `curl` and `-o /dev/null` instead of `-o NUL`.

```
curl.exe http://127.0.0.1:8000/health-flag
```

Expected: `ok`. With the database stopped (`docker compose stop db`) it is `unavailable` with status 503 and no other details. Start it again with `docker compose start db`.

Security headers on a page:

```
curl.exe -s -I http://127.0.0.1:8000/login
```

Expected: `Content-Security-Policy` with `script-src 'none'` and `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` and `Cache-Control: no-store`.

Logged-out requests and requests without a CSRF token:

```
curl.exe -s -o NUL -w "%{http_code} %{redirect_url}\n" http://127.0.0.1:8000/admin/users
curl.exe -s -o NUL -w "%{http_code}\n" -X POST http://127.0.0.1:8000/login
curl.exe -s -o NUL -w "%{http_code}\n" http://127.0.0.1:8000/logout
curl.exe -s -o NUL -w "%{http_code}\n" http://127.0.0.1:8000/persons/99999999999999999999/visits
```

Expected: `302 http://127.0.0.1:8000/login`, then `400` (no CSRF token), then `405` (logout is POST-only), then `404` (the id is too large to match any route, so it never reaches the database).

