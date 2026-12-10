"""Server-side validation rules shared by the API and the templates."""

import re

USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{4,24}$")
GMAIL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62})@gmail\.com$")
FLIGHT_NO_RE = re.compile(r"^[A-Za-z0-9]{2,3}[0-9]{1,5}[A-Za-z]?$")
RUNWAY_RE = re.compile(r"^[0-9]{1,2}[LCR]?$")


def validate_username(value: str) -> str | None:
    """Returns an error message, or None when valid."""
    value = (value or "").strip()
    if not value:
        return "Please enter a valid username."
    if len(value) < 4 or len(value) > 24:
        return "Username must be 4 to 24 characters long."
    if not USERNAME_RE.match(value):
        return "Username cannot contain spaces or unsupported special characters."
    if not re.search(r"[A-Za-z]", value) or not re.search(r"[0-9]", value):
        return "Username must contain letters and numbers."
    return None


def validate_email(value: str) -> str | None:
    value = (value or "").strip()
    if not value:
        return "Please enter a valid Gmail address."
    if not value.lower().endswith("@gmail.com"):
        return "Only @gmail.com email addresses are accepted."
    if len(value) > 255 or not GMAIL_RE.match(value):
        return "Please enter a valid Gmail address."
    return None


def validate_password(value: str) -> str | None:
    value = value or ""
    if len(value) < 8:
        return "Password must contain at least 8 characters."
    if len(value) > 128:
        return "Password must be 128 characters or fewer."
    if not re.search(r"[A-Za-z]", value) or not re.search(r"[0-9]", value):
        return "Password must contain at least one letter and one number."
    return None


def password_score(value: str) -> int:
    """0..4 strength score for the registration meter."""
    value = value or ""
    score = 0
    if len(value) >= 8:
        score += 1
    if len(value) >= 12:
        score += 1
    if re.search(r"[A-Z]", value) and re.search(r"[a-z]", value):
        score += 1
    if re.search(r"[^A-Za-z0-9]", value):
        score += 1
    return min(score, 4)


def normalise_email(value: str) -> str:
    return (value or "").strip().lower()


def normalise_username(value: str) -> str:
    return (value or "").strip().lower()


def validate_flight_no(value: str) -> str | None:
    if not (value or "").strip():
        return "Flight number is required."
    if not FLIGHT_NO_RE.match(value.strip().upper()):
        return "Use an airline code and number, for example OAT418."
    return None
