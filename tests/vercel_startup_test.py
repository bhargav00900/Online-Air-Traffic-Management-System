"""Exercise the deployed WSGI entry point with a read-only application bundle."""

import errno
import os
import sys
from pathlib import Path
from tempfile import gettempdir
from unittest.mock import patch


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    sys.dont_write_bytecode = True
    os.environ.update(
        VERCEL="1",
        AUTH_MODE="supabase",
        DATABASE_URL="postgresql://localhost/oatms_test",
        SUPABASE_URL="https://example.invalid",
        SUPABASE_ANON_KEY="test-only",
        SECRET_KEY="test-only",
        MONITOR_ENABLED="1",
        SEED_DEMO_DATA="1",
    )
    blocked = []

    def read_only(event, args):
        if event == "open":
            if not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
                return
        elif event not in {"os.mkdir", "os.remove", "os.rename", "os.rmdir"}:
            return
        if isinstance(args[0], (str, bytes)) and Path(os.fsdecode(args[0])).resolve().is_relative_to(root):
            blocked.append(event)
            raise OSError(errno.EROFS, "Read-only application bundle")

    sys.addaudithook(read_only)
    with patch("sqlalchemy.engine.Engine.connect", side_effect=AssertionError("Cold-start database access")), \
         patch("threading.Thread.start", side_effect=AssertionError("Cold-start thread")):
        from wsgi import app

        assert app.extensions["db"].engine.dialect.name == "postgresql"
        assert app.instance_path == gettempdir()
        response = app.test_client().get("/login", base_url="https://example.invalid")
        assert response.status_code == 200 and b"Supabase" in response.data
        assert "Secure" in response.headers["Set-Cookie"]
        assert not blocked, blocked

    from app import create_app
    from app.config import Config

    for uri in ("", "sqlite:///:memory:"):
        with patch.object(Config, "SQLALCHEMY_DATABASE_URI", uri):
            try:
                create_app()
            except RuntimeError as exc:
                assert "DATABASE_URL" in str(exc)
            else:
                raise AssertionError("Vercel accepted a missing or SQLite database")
    print("PASS: read-only Vercel WSGI startup, Supabase login page, secure cookie and PostgreSQL requirement")


if __name__ == "__main__":
    main()
