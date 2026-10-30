"""Input validation (SR-9). Each function returns the parsed value or raises ValidationError.

The error message is shown to the user, so it is generic and never repeats the input.
Read form values with request.form.get(name, ""), never request.form.to_dict() (mass assignment).
"""
import re
from datetime import date

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")  # same rule as the users.username CHECK
PASSWORD_MIN, PASSWORD_MAX = 12, 128                 # SR-1; the max also caps Argon2 work per attempt
MAX_ID = 2**63 - 1                                   # largest BIGINT
MAX_PAGE = 10000

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_ID = re.compile(r"[0-9]{1,19}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PAGE = re.compile(r"[0-9]{1,5}")


class ValidationError(ValueError):
    pass


def parse_id(raw, field: str, required: bool = True) -> int | None:
    if raw == "" and not required:
        return None
    if not isinstance(raw, str) or not _ID.fullmatch(raw) or not 1 <= int(raw) <= MAX_ID:
        raise ValidationError(f"Choose a valid {field}.")
    return int(raw)


def parse_choice(raw, allowed: tuple[str, ...], field: str) -> str:
    if raw not in allowed:
        raise ValidationError(f"Choose a valid {field}.")
    return raw


def clean_text(raw, field: str, max_len: int) -> str:
    text = raw.strip() if isinstance(raw, str) else ""
    if not 1 <= len(text) <= max_len or _CTRL.search(text):
        raise ValidationError(f"The {field} must be 1 to {max_len} characters, with no control characters.")
    return text


def parse_username(raw) -> str:
    if not isinstance(raw, str) or not USERNAME_RE.fullmatch(raw):
        raise ValidationError("Usernames are 3 to 32 letters, digits, '.', '_' or '-'.")
    return raw


def check_new_password(raw) -> str:
    if not isinstance(raw, str) or not PASSWORD_MIN <= len(raw) <= PASSWORD_MAX:
        raise ValidationError(f"Passwords must be {PASSWORD_MIN} to {PASSWORD_MAX} characters.")
    return raw


def parse_date(raw, field: str) -> date | None:
    if raw == "":
        return None
    try:
        if not isinstance(raw, str) or not _DATE.fullmatch(raw):
            raise ValueError
        value = date.fromisoformat(raw)
    except ValueError:
        raise ValidationError(f"The {field} date must be a real date (YYYY-MM-DD).") from None
    if not 2000 <= value.year <= 2100:
        raise ValidationError(f"The {field} date must be between 2000 and 2100.")
    return value


def parse_page(raw) -> int:
    if raw == "":
        return 1
    if not isinstance(raw, str) or not _PAGE.fullmatch(raw) or not 1 <= int(raw) <= MAX_PAGE:
        raise ValidationError("Invalid page number.")
    return int(raw)
