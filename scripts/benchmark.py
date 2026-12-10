"""Measure page response times and database work (read only).

Usage (from the project root):

    ./.venv/Scripts/python.exe scripts/benchmark.py

The script uses the Flask test client, so it exercises the same code path as
the running site without needing a browser. It signs in as the first active
administrator profile in the database and reports, for each page, the total
time and the number of SQL statements and connections used.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import event  # noqa: E402

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.models import Profile  # noqa: E402


class BenchConfig(Config):
    """Config without the background monitor, so timings stay comparable."""

    MONITOR_ENABLED = False

PAGES = [
    "/dashboard",
    "/flights",
    "/arrivals",
    "/departures",
    "/runways",
    "/radar",
    "/instructions",
    "/weather",
    "/alerts",
    "/reports",
    "/activity",
    "/users",
    "/settings",
    "/api/dashboard",
    "/api/radar/tracks",
    "/api/alerts",
    "/api/users",
    "/healthz",
]


def main() -> int:
    app = create_app(BenchConfig)
    counter = {"sql": 0, "connect": 0}

    engine = app.extensions["db"].engine

    @event.listens_for(engine, "before_cursor_execute")
    def _count_sql(*_args, **_kwargs):
        counter["sql"] += 1

    @event.listens_for(engine, "connect")
    def _count_connect(*_args, **_kwargs):
        counter["connect"] += 1

    with app.app_context():
        with session_scope() as db:
            user = (
                db.query(Profile)
                .filter(Profile.is_active.is_(True), Profile.role == "admin")
                .order_by(Profile.created_at.asc())
                .first()
            )
            uid = user.id if user else None
    if not uid:
        print("No active administrator profile found. Sign up first.")
        return 1

    client = app.test_client()
    with client.session_transaction() as session:
        session["uid"] = uid
        session["role"] = "admin"
        session["username"] = "benchmark"
        session["csrf"] = "benchmark-csrf"

    # Warm up: the first request pays for connection setup and caches.
    client.get("/dashboard")
    client.get("/dashboard")

    print(f"mode={'supabase' if app.config['AUTH_MODE'] == 'supabase' else 'local'} "
          f"db={'postgresql' if 'postgres' in str(engine.url) else 'sqlite'}")
    print(f"{'page':<22}{'status':>7}{'time_s':>9}{'sql':>6}{'conn':>6}")
    total_time = 0.0
    total_sql = 0
    for path in PAGES:
        counter["sql"] = 0
        counter["connect"] = 0
        start = time.perf_counter()
        response = client.get(path)
        elapsed = time.perf_counter() - start
        total_time += elapsed
        total_sql += counter["sql"]
        print(f"{path:<22}{response.status_code:>7}{elapsed:>9.3f}"
              f"{counter['sql']:>6}{counter['connect']:>6}")
    print(f"{'TOTAL':<22}{'':>7}{total_time:>9.3f}{total_sql:>6}")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    raise SystemExit(main())
