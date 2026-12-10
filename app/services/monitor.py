"""Runs the alert scan at most once every few seconds.

The scan reads flights, runways, alerts and advisories. Running it on every
dashboard or alerts page view multiplied the database work, and over a remote
database each query costs a network round trip. The scan is now throttled per
process; the manual "Scan" buttons still run it immediately.
"""

from __future__ import annotations

import threading
import time

from sqlalchemy import text

from ..db import session_scope
from .alerts import scan

INTERVAL_SECONDS = 20
_ADVISORY_LOCK_KEY = 7941021

_lock = threading.Lock()
_last_run = 0.0
_last_summary: dict | None = None


def run_scan(*, force: bool = False, background: bool = False) -> dict:
    """Return the scan summary, running the scan when it is due."""
    global _last_run, _last_summary
    now = time.monotonic()
    if not force and not background and _last_summary is not None and now - _last_run < INTERVAL_SECONDS:
        return _last_summary
    with _lock:
        now = time.monotonic()
        if not force and not background and _last_summary is not None and now - _last_run < INTERVAL_SECONDS:
            return _last_summary
        with session_scope() as db:
            is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"
            if is_pg:
                if force:
                    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADVISORY_LOCK_KEY})
                else:
                    acquired = db.execute(
                        text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": _ADVISORY_LOCK_KEY}
                    ).scalar()
                    if not acquired:
                        return _last_summary or {"created": 0, "resolved": 0, "open": 0}
            summary = scan(db)
        _last_run = time.monotonic()
        _last_summary = summary
        return summary
