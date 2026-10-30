"""Password hashing, session tokens and HTTP security headers."""
import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()  # argon2-cffi's default type is Argon2id (SR-1)
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    """Always runs one Argon2 verify (a dummy hash for unknown users) so timing doesn't reveal usernames."""
    try:
        ok = _hasher.verify(stored or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return ok and stored is not None


def needs_rehash(stored: str) -> bool:
    return _hasher.check_needs_rehash(stored)


def new_token() -> tuple[str, str]:
    """A session token for the cookie and its hash for the database (SR-5)."""
    token = secrets.token_urlsafe(32)  # 32 random bytes = 256 bits
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# SR-8: the templates have no JavaScript and no inline styles, so the CSP can be strict
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'none'; object-src 'none'; base-uri 'none'; "
                               "form-action 'self'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def add_headers(resp):
    resp.headers.update(SECURITY_HEADERS)
    if resp.mimetype == "text/html":
        resp.headers["Cache-Control"] = "no-store"  # pages show personal data; don't keep them in caches
    return resp
