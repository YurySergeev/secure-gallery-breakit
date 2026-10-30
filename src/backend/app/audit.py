"""Audit log (SR-11). The app may only INSERT into audit_logs; the database refuses UPDATE and DELETE.

Never put secrets or cookie values in `target`.
"""
from flask import g, has_request_context, request

from . import db
from .validation import _CTRL

ACTIONS = { "login", "login_failed", "login_locked", 
            "logout", "access_denied", "csrf_rejected", 
            "rate_limited", "record_event", "create_user", 
            "change_role", "deactivate_user", "create_person",
            "create_room", "rename_room", "create_admin"}

OUTCOMES = ("success", "failure", "denied")


def audit(action: str, outcome: str, target: str | None = None, user_id: int | None = None) -> None:
    if action not in ACTIONS or outcome not in OUTCOMES:
        raise ValueError("unknown audit action or outcome")
    if user_id is None and g.get("user"):
        user_id = g.user["id"]
    if target is not None:
        target = _CTRL.sub(" ", target)[:200]  # no CR/LF log injection
    ip = (request.remote_addr or "")[:45] if has_request_context() else None
    with db.transaction():
        db.execute(
            "INSERT INTO audit_logs (user_id, action, target, outcome, ip) VALUES (%s, %s, %s, %s, %s)",
            (user_id, action, target, outcome, ip),
        )
