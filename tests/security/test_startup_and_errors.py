import pytest

from app import create_app, db


def test_app_refuses_to_start_without_secret_key(monkeypatch):
    # SR-13
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        create_app()


def test_app_refuses_a_short_secret_key(monkeypatch):
    # SR-13
    monkeypatch.setenv("SECRET_KEY", "short")
    with pytest.raises(RuntimeError):
        create_app()


def test_health_flag_hides_details_when_database_is_down(client):
    # SR-12: no stack trace, driver name or connection details
    response = client.get("/health-flag")
    assert response.status_code == 503
    assert response.data == b"unavailable"


def test_db_helper_rejects_sql_without_matching_parameters():
    # SR-2: values must be passed as %s parameters, never pasted into the SQL
    with pytest.raises(ValueError):
        db.fetch_one("SELECT * FROM users WHERE username = %s")
    with pytest.raises(ValueError):
        db.fetch_one("SELECT * FROM users WHERE username = 'admin'", ("extra",))


def test_404_page_is_generic(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert b"Page not found" in response.data
    assert b"Traceback" not in response.data


def test_405_page_is_generic_and_lists_allowed_methods(client):
    response = client.post("/health-flag")
    assert response.status_code == 405
    assert b"Method not allowed" in response.data
    assert "GET" in response.headers["Allow"]


def test_security_headers_on_every_response(client):
    # SR-8: strict CSP and anti-framing on pages, errors and plain-text responses alike
    for path in ["/no-such-page", "/health-flag", "/static/css/style.css"]:
        headers = client.get(path).headers
        assert "script-src 'none'" in headers["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["X-Content-Type-Options"] == "nosniff"


def test_html_is_not_cached(client):
    assert client.get("/no-such-page").headers["Cache-Control"] == "no-store"


def test_cookie_and_body_limits(monkeypatch):
    # SR-5/SR-6: Secure by default; COOKIE_SECURE=false only for script clients over plain http
    monkeypatch.setenv("SECRET_KEY", "test-only-" + "x" * 40)
    config = create_app().config
    assert config["SESSION_COOKIE_SECURE"] and config["AUTH_COOKIE_SECURE"]
    assert config["SESSION_COOKIE_HTTPONLY"] and config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert config["MAX_CONTENT_LENGTH"] == 16 * 1024
    monkeypatch.setenv("COOKIE_SECURE", "false")
    assert not create_app().config["AUTH_COOKIE_SECURE"]
