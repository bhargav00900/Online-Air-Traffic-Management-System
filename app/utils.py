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


def _use_12h() -> bool:
    try:
        from flask import g, has_request_context

        if has_request_context():
            state = getattr(g, "_shell_state", None)
            prefs = state[1] if state and len(state) > 1 else None
            if prefs is not None:
                return prefs.time_format == "12h"
    except Exception:  # noqa: BLE001
        pass
    return False


def fmt_dt(value: datetime | None, with_seconds: bool = False) -> str:
    if not value:
        return "—"
    if _use_12h():
        fmt = "%d %b %Y %I:%M:%S %p UTC" if with_seconds else "%d %b %Y %I:%M %p UTC"
        return value.strftime(fmt)
    return value.strftime("%d %b %Y %H:%M" + (":%S" if with_seconds else "") + " UTC")


def fmt_time(value: datetime | None) -> str:
    if not value:
        return "—"
    return value.strftime("%I:%M %p" if _use_12h() else "%H:%M")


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
    return (request.remote_addr or "unknown")[:64]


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
