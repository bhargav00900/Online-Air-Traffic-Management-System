"""Application configuration.

All secrets come from environment variables (see .env.example).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"

load_dotenv(BASE_DIR / ".env")


def _normalise_db_url(url: str) -> str:
    """Render/Supabase hand out "postgres://" URLs; SQLAlchemy needs a driver."""
    url = (url or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql+pg8000://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+pg8000://" + url[len("postgresql://") :]
    return url


def _default_sqlite() -> str:
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{(INSTANCE_DIR / 'oatms.db').as_posix()}"


def _flag(name: str, default: str = "0") -> bool:
    return str(os.getenv(name, default)).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "oatms-dev-only-secret-change-me")
    SQLALCHEMY_DATABASE_URI = _normalise_db_url(os.getenv("DATABASE_URL", "")) or _default_sqlite()

    AUTH_MODE = os.getenv("AUTH_MODE", "local").strip().lower()
    SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
    SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")

    APP_BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:5000").rstrip("/")
    COOKIE_SECURE = _flag("COOKIE_SECURE")
    SEED_DEMO_DATA = _flag("SEED_DEMO_DATA", "1")

    SESSION_COOKIE_NAME = "oatms_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8  # 8 hours for non-"remember me" sessions

    JSON_SORT_KEYS = False
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # reject oversized request bodies

    # Simulated operation tuning (radar / demo data)
    SIMULATION_MODE = True
