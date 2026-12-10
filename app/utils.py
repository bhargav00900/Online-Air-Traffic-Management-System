"""Shared helpers: time handling, serialisation, activity logging."""

from datetime import datetime, timedelta, timezone

from flask import request


def iso(value: datetime | None) -> str | None:
    """Serialise a naive-UTC datetime as an ISO string with Z."""
    if not value:
        return None
    return value.replace(microsecond=0).isoformat() + "Z"


def parse_dt(value, field: str = "date") -> datetime | None:
    """Parse an ISO string or a datetime-local value into naive UTC."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"Invalid {field.replace('_', ' ')}.")
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.replace(microsecond=0, second=parsed.second)


def to_local_input(value: datetime | None) -> str:
    """Format for <input type=datetime-local>, treating stored value as UTC."""
    if not value:
        return ""
    return value.strftime("%Y-%m-%dT%H:%M")


def fmt_dt(value: datetime | None, with_seconds: bool = False) -> str:
    if not value:
        return "—"
    return value.strftime("%d %b %Y %H:%M" + (":%S" if with_seconds else "") + " UTC")


def fmt_time(value: datetime | None) -> str:
    return value.strftime("%H:%M") if value else "—"


def fmt_day(value: datetime | None) -> str:
    return value.strftime("%d %b") if value else "—"


def minutes_between(a: datetime | None, b: datetime | None) -> int:
    if not a or not b:
        return 0
    return int((b - a).total_seconds() // 60)


def initials(name: str) -> str:
    parts = [p for p in (name or "").split() if p]
    if not parts:
        return "AT"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.remote_addr or "unknown"


def as_int(value, default=0, minimum=None, maximum=None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    if minimum is not None:
        parsed = max(minimum, parsed)
    if maximum is not None:
        parsed = min(maximum, parsed)
    return parsed


def as_float(value, default=0.0, minimum=None, maximum=None) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = default
    if minimum is not None:
        parsed = max(minimum, parsed)
    if maximum is not None:
        parsed = min(maximum, parsed)
    return round(parsed, 1)


def utc_day_start(days_ago: int = 0) -> datetime:
    today = datetime.now(timezone.utc).replace(tzinfo=None)
    return (today - timedelta(days=days_ago)).replace(hour=0, minute=0, second=0, microsecond=0)
