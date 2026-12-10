"""Runs the alert scan at most once every few seconds.

The scan reads flights, runways, alerts and advisories. Running it on every
dashboard or alerts page view multiplied the database work, and over a remote
database each query costs a network round trip. The scan is now throttled per
process; the manual "Scan" buttons still run it immediately.
"""

from __future__ import annotations

import threading
import time

from ..db import session_scope
from .alerts import scan

INTERVAL_SECONDS = 20

_lock = threading.Lock()
_last_run = 0.0
_last_summary: dict | None = None


def run_scan(*, force: bool = False) -> dict:
    """Return the scan summary, running the scan when it is due."""
    global _last_run, _last_summary
    now = time.monotonic()
    if not force and _last_summary is not None and now - _last_run < INTERVAL_SECONDS:
        return _last_summary
    with _lock:
        now = time.monotonic()
        if not force and _last_summary is not None and now - _last_run < INTERVAL_SECONDS:
            return _last_summary
        with session_scope() as db:
            summary = scan(db)
        _last_run = time.monotonic()
        _last_summary = summary
        return summary
