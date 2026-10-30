# Security Requirements (SR)

[Back to README](../README.md)

The app must meet these 14 security requirements.
1. **Password storage:** Passwords must be stored only as hashes, must be 12 to 128 characters long.
2. **SQL injection:** Every database query must use parameters. User input is never pasted into SQL text.
3. **Access control:** The server must check the user's login and role on every request. Anything not explicitly allowed is denied. Only the login page, the health check and static files (CSS, images) work without logging in.
4. **Own records only (IDOR):** A guest must see only their own visit history. The server takes the guest's identity from the login session only.
5. **Sessions:** Session tokens must be random 256-bit values, stored as hashes. Each login gets a new token. A session ends after 30 minutes idle, after 8 hours total, at logout, or when the user's role changes or the account is deactivated.
6. **CSRF:** Every action that changes data must be a POST with a valid CSRF token; anything without one is rejected. GET requests never change data.
7. **Brute force:** An account must lock for 15 minutes after 5 failed logins in a row, and the login page allows at most 10 attempts per minute from one IP address.
8. **XSS and browser headers:** User text must always be shown as text. Every response includes security headers that block scripts from other sites and stop other sites from framing the app.
9. **Input validation:** The server must check the type, length and format of every input and reject anything that doesn't fit.
10. **Gallery rules:** Each enter or leave event must follow the [gallery state rules](functional-requirements.md). It is checked and saved in one database transaction that locks the person's record, so duplicate or simultaneous requests can't create an impossible state. Event times come from the server.
11. **Audit log:** Logins, logouts, account and room changes, gallery events and denied requests must be logged with the time, user, action, result and IP address. The app can add audit records but can't change or delete them, and it never logs passwords or tokens.
12. **Error handling:** Errors show a generic page only.
13. **Secrets:** Passwords and keys must live only in `.env` file, which is never committed. There are no default accounts: the first admin is created with a command that asks for the password.
14. **Least privilege:** The app must use a limited database account, the web container must not run as root, the database can't be reachable from outside.
