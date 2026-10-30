# Technology Stack

[Back to README](../README.md)

The app is based on Flask, PostgreSQL and Jinja2 templates, run with Docker Compose.

| Layer | Choice | Security reason |
| --- | --- | --- |
| Deployment | Docker Compose: one container for the web app, one for the database | One command starts it the same way on any computer; the database can't be reached from outside |
| Backend | Flask split into login, admin and gallery | Clear separation of functionality |
| Pages | Jinja2 HTML templates | Shows user text as plain text |
| Database access | psycopg with parameterized queries | User input never becomes part of the SQL, which stops SQL injection |
| Passwords | Argon2id hashing | Passwords are never stored as plain text |
| Sessions | A random token in the login cookie; the database keeps only a hash of it | Logout ends session, a new token at every login stops attackers from planting one |
| CSRF | Flask-WTForms | Every form carries a secret token, so other websites can't submit forms as the user |
| Brute force | Flask-Limiter + account lockout | Limits how fast anyone can guess passwords |
| Secrets | A `.env` file that stays off GitHub, a blank `.env.example` template | Passwords and keys never end up in the code on GitHub |
| Tests | pytest, run automatically by GitHub Actions on every push | Catch bugs. |
