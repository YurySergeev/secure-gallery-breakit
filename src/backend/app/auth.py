"""

Login, logout, server-side sessions and access control (FR-1, SR-3, SR-5, SR-6, SR-7).

Who is logged in comes only from the sg_session cookie, looked up by its SHA-256 hash in the sessions
table.

"""
from functools import wraps

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session

from . import db
from .audit import audit
from .extensions import csrf, limiter
from .security import hash_password, hash_token, needs_rehash, new_token, verify_password
from .validation import PASSWORD_MAX, USERNAME_RE

bp = Blueprint("auth", __name__)

COOKIE = "sg_session"
IDLE_MIN = 30      # SR-5: idle timeout
MAX_HOURS = 8      # SR-5: absolute lifetime
LOCK_AFTER = 5     # SR-7: failed logins before lockout
LOCK_MIN = 15
PUBLIC = {"auth.login", "static", "health_flag"}
GENERIC = "Username or password is incorrect."  # the same for unknown, wrong, locked, inactive


def load_user():
    """before_request: sets g.user from the session cookie, or None. Runs before the CSRF check."""
    g.user = None
    if request.endpoint in ("static", "health_flag"):
        return
    token = request.cookies.get(COOKIE)
    if not token or len(token) > 64:
        return
    row = db.fetch_one(
        "SELECT s.id AS session_id, u.id, u.username, u.role, u.person_id "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = %s AND u.is_active "
        "AND s.last_seen_at > now() - make_interval(mins => %s) "
        "AND s.created_at > now() - make_interval(hours => %s)",
        (hash_token(token), IDLE_MIN, MAX_HOURS),
    )
    if row is None:
        g.drop_cookie = True
        return
    db.execute("UPDATE sessions SET last_seen_at = now() WHERE id = %s", (row["session_id"],))
    g.user = row


def enforce_login():
    """before_request, before CSRF: default-deny. Every page except the public ones needs a login (SR-3).

    Running before the CSRF check means an anonymous POST is redirected without writing an audit row.
    """
    if request.endpoint in PUBLIC or request.endpoint is None:  # None: no such route, will 404
        return None
    if g.user is None:
        return redirect("/login")
    return None


def require_role(*roles):
    """Put on every non-public view, even ones all roles may open, so the route inventory test can check it."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None or g.user["role"] not in roles:
                audit("access_denied", "denied", target=request.path)
                abort(403)
            return view(*args, **kwargs)
        wrapper.required_roles = roles
        return wrapper
    return decorator


def refresh_cookie(resp):
    """after_request: clear a cookie whose session expired or no longer exists."""
    if g.get("drop_cookie"):
        resp.delete_cookie(COOKIE, path="/")
    return resp


def set_auth_cookie(resp, token: str) -> None:
    # no max_age: the server enforces expiry, and the cookie goes when the browser closes
    resp.set_cookie(COOKIE, token, httponly=True, secure=current_app.config["AUTH_COOKIE_SECURE"],
                    samesite="Lax", path="/")


@bp.route("/login", methods=["GET", "POST"])
@csrf.exempt  # not unprotected: checked below, after the rate limit (a decorated limit runs only once the view is called)
@limiter.limit(lambda: current_app.config["LOGIN_RATE_LIMIT"], methods=["POST"])
def login():
    if request.method == "GET":
        if g.user is not None:
            return redirect("/")
        return render_template("login.html")
    csrf.protect()  # SR-6; a POST without a valid token still counts toward the SR-7 limit

    username = request.form.get("username", "")
    password = request.form.get("password", "")
    ok_format = USERNAME_RE.fullmatch(username) and 1 <= len(password) <= PASSWORD_MAX
    with db.transaction():
        u = db.fetch_one(
            "SELECT id, password_hash, is_active, failed_logins, locked_until > now() AS locked "
            "FROM users WHERE lower(username) = lower(%s) FOR UPDATE",
            (username,),
        ) if ok_format else None
        if u is None:
            verify_password(None, password[:PASSWORD_MAX])  # same work as a real check (no username timing leak)
            fail = ("login_failed", None, None)              # never log the attempted name
        elif u["locked"]:
            verify_password(None, password[:PASSWORD_MAX])  # dummy check, so a locked account isn't faster
            fail = ("login_locked", None, u["id"])           # the real hash is never checked while locked
        elif not verify_password(u["password_hash"], password) or not u["is_active"]:
            n = u["failed_logins"] + 1
            if n >= LOCK_AFTER:
                db.execute("UPDATE users SET failed_logins = 0, locked_until = now() + make_interval(mins => %s) "
                           "WHERE id = %s", (LOCK_MIN, u["id"]))
                fail = ("login_locked", f"locked after {LOCK_AFTER} failures", u["id"])
            else:
                db.execute("UPDATE users SET failed_logins = %s WHERE id = %s", (n, u["id"]))
                fail = ("login_failed", None, u["id"])
        else:
            fail = None
            db.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = %s", (u["id"],))
            if needs_rehash(u["password_hash"]):
                db.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(password), u["id"]))
            if g.user is not None:  # logging in over an existing session ends it, whoever it belonged to
                db.execute("DELETE FROM sessions WHERE id = %s", (g.user["session_id"],))
            db.execute("DELETE FROM sessions WHERE user_id = %s AND (last_seen_at <= now() - make_interval(mins => %s) "
                       "OR created_at <= now() - make_interval(hours => %s))", (u["id"], IDLE_MIN, MAX_HOURS))
            token, token_hash = new_token()
            db.execute("INSERT INTO sessions (user_id, token_hash, ip) VALUES (%s, %s, %s)",
                       (u["id"], token_hash, (request.remote_addr or "")[:45]))
    if fail:
        audit(fail[0], "failure", target=fail[1], user_id=fail[2])
        flash(GENERIC, "error")
        return render_template("login.html"), 401
    session.clear()  # new Flask session, so a new CSRF secret (no fixation)
    audit("login", "success", user_id=u["id"])
    resp = redirect("/")
    set_auth_cookie(resp, token)
    return resp


@bp.post("/logout")
@require_role("guest", "employee", "admin")
def logout():
    db.execute("DELETE FROM sessions WHERE id = %s", (g.user["session_id"],))
    audit("logout", "success")
    session.clear()
    resp = redirect("/login", 303)
    resp.delete_cookie(COOKIE, path="/")
    return resp
