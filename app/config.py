"""Application configuration.

All secrets come from environment variables (see .env.example).
"""

import os
import re
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"
VERCEL_RUNTIME = os.getenv("VERCEL") == "1"

if not VERCEL_RUNTIME:
    load_dotenv(BASE_DIR / ".env")


def _postgres_driver() -> str:
    """Use psycopg when it is installed, otherwise fall back to pg8000.

    psycopg sends a query with its parameters in one network round trip;
    pg8000 needs three. Against a remote Supabase pooler that is the
    difference between a slow page and a fast one.
    """
    try:
        import psycopg  # noqa: F401
    except ImportError:
        return "pg8000"
    return "psycopg"


def _normalise_db_url(url: str) -> str:
    """Turn a Supabase / Render URL into one that the installed driver accepts.

    - ``postgres://`` and ``postgresql://`` need the driver name.
    - libpq options such as ``?sslmode=require`` must go: the app sets TLS in
      ``app/db.py`` for both drivers.
    """
    url = (url or "").strip()
    if re.match(r"^postgres(ql)?(\+(pg8000|psycopg))?://", url):
        url = re.sub(
            r"^postgres(ql)?(\+(pg8000|psycopg))?://",
            f"postgresql+{_postgres_driver()}://",
            url,
        )
        url = url.split("?", 1)[0].split("#", 1)[0]
    return url


def _default_sqlite() -> str:
    return f"sqlite:///{(INSTANCE_DIR / 'oatms.db').as_posix()}"


def _flag(name: str, default: str = "0") -> bool:
    return str(os.getenv(name, default)).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "oatms-dev-only-secret-change-me")
    AUTH_MODE = os.getenv("AUTH_MODE", "supabase" if VERCEL_RUNTIME else "local").strip().lower()
    SQLALCHEMY_DATABASE_URI = _normalise_db_url(os.getenv("DATABASE_URL", ""))
    if not SQLALCHEMY_DATABASE_URI and AUTH_MODE == "local" and not VERCEL_RUNTIME:
        SQLALCHEMY_DATABASE_URI = _default_sqlite()

    SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
    SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")

    APP_BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:5000").rstrip("/")
    COOKIE_SECURE = _flag("COOKIE_SECURE")
    SESSION_COOKIE_SECURE = VERCEL_RUNTIME or COOKIE_SECURE
    SEED_DEMO_DATA = _flag("SEED_DEMO_DATA", "1")

    SESSION_COOKIE_NAME = "oatms_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # Upper bound accepted by Flask's signed cookie serializer; actual per-user
    # expiry (8h default vs 30d remember-me) is enforced in OatmsSessionInterface
    # and shell_state() without mutating app config.
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)

    # Number of trusted reverse proxies in front of Flask (1 on Render, 0 locally).
    PROXY_FIX_COUNT = max(0, int(os.getenv("PROXY_FIX_COUNT", "0") or 0))

    JSON_SORT_KEYS = False
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # reject oversized request bodies

    # Simulated operation tuning (radar / demo data)
    SIMULATION_MODE = True
    # Background alert scan. Turn it off for scripts that only measure the app.
    MONITOR_ENABLED = _flag("MONITOR_ENABLED", "1")
