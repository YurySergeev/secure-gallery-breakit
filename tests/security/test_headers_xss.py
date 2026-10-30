"""SR-8 and SR-12: security headers on every response, and error pages that never leak internals."""
import pytest
from helpers import add_user, login

LEAKS = [b"Traceback", b"psycopg", b"Werkzeug", b"File \"", b"gallery_app", b"SELECT "]


def check_headers(response, path):
    csp = response.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp and "script-src 'none'" in csp and "frame-ancestors 'none'" in csp, path
    assert response.headers["X-Frame-Options"] == "DENY", path
    assert response.headers["X-Content-Type-Options"] == "nosniff", path
    assert response.headers["Referrer-Policy"] == "same-origin", path
    if response.mimetype == "text/html":
        assert response.headers["Cache-Control"] == "no-store", path
    for leak in LEAKS:
        assert leak not in response.data, (path, leak)


def test_headers_logged_out(web):
    for path in ["/login", "/no-such-page", "/health-flag", "/static/css/style.css", "/"]:
        check_headers(web.get(path), path)
    check_headers(web.post("/login"), "POST /login without CSRF")
    check_headers(web.put("/login"), "PUT /login")


def test_headers_logged_in(web, admin_db):
    add_user(admin_db, "boss", "admin")
    login(web, "boss")
    for path in ["/", "/occupancy", "/history", "/events/new", "/me/visits", "/admin/users", "/admin/audit",
                 "/admin/users/1/role", "/persons/999/visits", "/history?page=0"]:
        check_headers(web.get(path), path)


def test_unexpected_error_gives_a_generic_500(app, admin_db):
    app.config["PROPAGATE_EXCEPTIONS"] = False  # behave like production, not like a test

    @app.get("/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    web = app.test_client()
    add_user(admin_db, "boss", "admin")
    login(web, "boss")
    response = web.get("/boom")
    assert response.status_code == 500
    assert b"Something went wrong" in response.data
    assert b"secret internal detail" not in response.data
    check_headers(response, "/boom")


def test_database_outage_gives_a_generic_500(client):
    client.application.config["PROPAGATE_EXCEPTIONS"] = False
    client.set_cookie("sg_session", "x" * 43)  # forces a session lookup against the (unreachable) database
    response = client.get("/")
    assert response.status_code == 500
    assert b"Something went wrong" in response.data
    check_headers(response, "/ with database down")


@pytest.mark.parametrize("path", ["/login"])
def test_login_page_has_no_inline_script_or_style(web, path):
    # the CSP blocks inline code, so the pages must not depend on any
    page = web.get(path).data
    assert b"<script" not in page and b"style=" not in page and b"onclick" not in page
