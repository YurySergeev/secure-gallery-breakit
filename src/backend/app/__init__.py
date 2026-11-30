
import contextlib
import os
from pathlib import Path

import psycopg
from flask import Flask, g, render_template, request
from flask_wtf.csrf import CSRFError
from limits import RateLimitItemPerMinute

from . import admin, auth, cli, db, gallery, security
from .audit import audit
from .extensions import csrf, limiter

# src/frontend locally, /src/frontend in the container
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
AUDIT_429_EVERY = RateLimitItemPerMinute(1)  # at most one rate_limited audit row per client per minute


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(FRONTEND / "templates"),
        static_folder=str(FRONTEND / "static"),
    )
    # false only for script clients over plain http; browsers send Secure cookies to localhost
    cookie_secure = os.environ.get("COOKIE_SECURE", "true").lower() != "false"
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", ""),
        # the Flask session cookie holds only the CSRF secret and flash messages, never who is logged in
        SESSION_COOKIE_NAME="sg_flask",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cookie_secure,
        AUTH_COOKIE_SECURE=cookie_secure,
        LOGIN_RATE_LIMIT=os.environ.get("LOGIN_RATE_LIMIT", "10 per minute"),  # SR-7
        MAX_CONTENT_LENGTH=16 * 1024,  # no form needs more; bigger bodies get 413
        WTF_CSRF_TIME_LIMIT=None,      # the token lives as long as the Flask session
    )
    if test_config:
        app.config.update(test_config)

    # refuse to start without a real secret key - SR13
    if len(app.config["SECRET_KEY"]) < 32:
        raise RuntimeError("SECRET_KEY is missing or too short; check .env")

    # before_request hooks run in this order: who is logged in, login required, CSRF check.
    # Anonymous POSTs are redirected before the CSRF check, so they can't write audit rows (breakit #2).
    # /login is exempt from the CSRF hook and checks its token itself, after its rate limit.
    db.init_app(app)
    cli.init_app(app)  # flask create-admin
    app.before_request(auth.load_user)  # first, so CSRF failures are audited with the user
    app.before_request(auth.enforce_login)
    csrf.init_app(app)
    limiter.init_app(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(gallery.bp)
    app.register_blueprint(admin.bp)

    @app.get("/health-flag")
    def health_flag():
        # SR-12:  only error details
        if db.ping():
            return "ok", 200, {"Content-Type": "text/plain"}
        return "unavailable", 503, {"Content-Type": "text/plain"}

    app.after_request(security.add_headers)
    app.after_request(auth.refresh_cookie)

    # SR-12: generic error pages, never error details
    errors = {
        400: ("Bad request", "The request couldn't be processed."),
        403: ("Access denied", "You don't have permission to open this page."),
        404: ("Page not found", "The page you asked for doesn't exist."),
        405: ("Method not allowed", "That action isn't allowed on this page."),
        413: ("Request too large", "The form you sent is too large."),
        429: ("Too many requests", "Please wait a minute and try again."),
        500: ("Something went wrong", "Please try again later."),
    }

    def error_page(code):
        title, message = errors[code]
        return render_template("error.html", code=code, title=title, message=message), code

    for code in (400, 403, 404, 413, 500):  # the 500 handler must not touch the database
        app.register_error_handler(code, lambda error, code=code: error_page(code))

    @app.errorhandler(405)
    def method_not_allowed(error):
        body, code = error_page(405)
        return body, code, {"Allow": ", ".join(sorted(error.valid_methods or []))}

    @app.errorhandler(429)
    def too_many_requests(error):
        # one row per client per minute: a flood of limited requests must not flood the audit log (breakit #2)
        if limiter.limiter.hit(AUDIT_429_EVERY, "audit-rate-limited", request.remote_addr or ""):
            with contextlib.suppress(psycopg.Error):  # still show the page if the database is down
                audit("rate_limited", "denied", target=request.path)
        return error_page(429)

    @app.errorhandler(CSRFError)
    def csrf_rejected(error):
        with contextlib.suppress(psycopg.Error):
            audit("csrf_rejected", "denied", target=request.path)
        return render_template("error.html", code=400, title=errors[400][0],
                               message="Your form expired. Reload the page and try again."), 400

    @app.context_processor
    def inject_user():
        return {"user": g.get("user")}

    return app
