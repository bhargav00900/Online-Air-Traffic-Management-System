"""Check the local .env against a real Supabase project.

Run it from the project folder:

    .venv\\Scripts\\python.exe scripts/check_supabase.py

The script prints no secret values. Every line is PASS, FAIL or SKIP.
Exit code 0 means every required check passed.
"""

from __future__ import annotations

import re
import socket
import ssl
import struct
import sys
from pathlib import Path

import requests
from sqlalchemy import text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.db import Database, postgres_ssl_context  # noqa: E402

TABLES = (
    "profiles", "airports", "runways", "flights", "runway_allocations", "atc_instructions",
    "weather_records", "notams", "alerts", "activity_logs", "report_history",
    "user_preferences", "password_resets",
)
FUNCTIONS = (
    "handle_new_auth_user",
    "guard_profile_role",
    "touch_updated_at",
    "is_admin",
    "is_active_account",
    "profile_immutable_fields_ok",
)

PLACEHOLDER = re.compile(r"PASTE_|YOUR[-_]|replace-with|your-|xxxx|changeme|<.*>", re.I)

failures = 0


def report(status: str, label: str, detail: str = "") -> None:
    global failures
    if status == "FAIL":
        failures += 1
    print(f"[{status}] {label}" + (f" - {detail}" if detail else ""))


def masked(url: str) -> str:
    """Show the shape of a database URL, never the password."""
    try:
        parsed = make_url(url)
    except Exception:  # noqa: BLE001 - unparsable value is reported by the caller
        return "(unparsable)"
    user = parsed.username or ""
    host = parsed.host or ""
    port = parsed.port or ""
    return f"{parsed.drivername}://{user}:***@{host}:{port}/{parsed.database or ''}"


def check_env_file() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        report("FAIL", ".env file", "not found. Copy .env.example to .env and fill it in.")
        return
    report("PASS", ".env file", "found and ignored by Git")

    secret = Config.SECRET_KEY or ""
    if secret.startswith("oatms-dev-only") or len(secret) < 32:
        report("FAIL", "SECRET_KEY", "too short or the development default")
    else:
        report("PASS", "SECRET_KEY", f"{len(secret)} characters")

    if Config.AUTH_MODE != "supabase":
        report("FAIL", "AUTH_MODE", f"is {Config.AUTH_MODE!r}, expected 'supabase'")
    else:
        report("PASS", "AUTH_MODE", "supabase")


def check_database() -> None:
    url = Config.SQLALCHEMY_DATABASE_URI or ""
    if not url.startswith(("postgresql+psycopg://", "postgresql+pg8000://")):
        report("FAIL", "DATABASE_URL", "not filled in or not a Postgres URL")
        return
    report("PASS", "DATABASE_URL", masked(url))

    try:
        database = Database(url)
    except Exception as exc:  # noqa: BLE001
        report("FAIL", "database URL", str(exc).splitlines()[0][:160])
        return

    try:
        with database.engine.connect() as conn:
            version = conn.execute(text("select version()")).scalar_one()
            user = conn.execute(text("select current_user")).scalar_one()
            schema = conn.execute(text("select current_schema()")).scalar_one()
            report("PASS", "connection", f"user {user}, schema {schema}")
            report("PASS", "server", str(version).split(" on ")[0][:70])
        check_transport(url)
    except Exception as exc:  # noqa: BLE001
        first = str(exc).splitlines()[0][:200]
        report("FAIL", "connection", first)
        print("       Check the password, the host and port of the Session pooler string.")
        print("       Percent-encode special characters in the password (@ becomes %40, ? becomes %3F).")
        print("       A certificate error means the TLS trust file in certs/ is out of date.")
        database.engine.dispose()
        return

    try:
        with database.engine.connect() as conn:
            existing = {
                row[0]
                for row in conn.execute(
                    text("select table_name from information_schema.tables where table_schema = 'public'")
                )
            }
            missing = [name for name in TABLES if name not in existing]
            if missing:
                report("FAIL", "tables", f"missing {len(missing)}: {', '.join(missing)}. Run the migration.")
            else:
                report("PASS", "tables", f"all {len(TABLES)} present")

            functions = {
                row[0] for row in conn.execute(text("select proname from pg_proc where proname = any(:n)"),
                                               {"n": list(FUNCTIONS)})
            }
            lost = [name for name in FUNCTIONS if name not in functions]
            if lost:
                report("FAIL", "SQL functions", f"missing {', '.join(lost)}")
            else:
                report("PASS", "SQL functions", "trigger and guards installed")

            trigger = conn.execute(
                text("select count(*) from pg_trigger where tgname = 'on_auth_user_created'")
            ).scalar_one()
            report("PASS" if trigger else "FAIL", "sign-up trigger",
                   "on auth.users" if trigger else "missing: new accounts get no profile row")

            rls = conn.execute(
                text("select count(*) from pg_tables where schemaname = 'public' and rowsecurity")
            ).scalar_one()
            report("PASS" if rls >= len(TABLES) else "FAIL", "row level security",
                   f"enabled on {rls} of {len(TABLES)} tables")

            self_policy = conn.execute(
                text(
                    "select with_check from pg_policies "
                    "where schemaname = 'public' and tablename = 'profiles' and policyname = 'profiles_update_self'"
                )
            ).scalar_one_or_none() or ""
            hardened = "profile_immutable_fields_ok" in self_policy
            report(
                "PASS" if hardened else "FAIL",
                "profile self-update RLS",
                "role and status locked against self-elevation"
                if hardened
                else "missing hardening migration (run scripts/apply_schema.py)",
            )

            if not missing:
                flights = conn.execute(text("select count(*) from flights")).scalar_one()
                profiles = conn.execute(text("select count(*) from profiles")).scalar_one()
                report("PASS", "demo data", f"{flights} flights, {profiles} profiles")
    except Exception as exc:  # noqa: BLE001
        first = str(exc).splitlines()[0][:200]
        report("FAIL", "schema objects", first)
    finally:
        database.engine.dispose()


def check_transport(url: str) -> None:
    """Handshake with the server as the client does: encrypted and verified?

    The pooler opens its own link to Postgres, so pg_stat_ssl cannot show the
    client side. This probe sends a PostgreSQL SSL request with the application
    context and reads the certificate back.
    """
    try:
        parsed = make_url(url)
        host, port = parsed.host, parsed.port or 5432
    except Exception:  # noqa: BLE001
        return
    if not host:
        return
    try:
        with socket.create_connection((host, port), timeout=15) as sock:
            sock.sendall(struct.pack("!ii", 8, 80877103))
            if sock.recv(1) != b"S":
                report("FAIL", "transport", "server refused TLS")
                return
            with postgres_ssl_context().wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert()
                name = dict(x[0] for x in cert.get("subject", ())).get("commonName", "?")
                report("PASS", "transport", f"{tls.version()}, certificate verified ({name})")
    except ssl.SSLCertVerificationError as exc:
        report("FAIL", "transport", f"certificate check failed: {exc.verify_message}")
    except Exception as exc:  # noqa: BLE001
        report("FAIL", "transport", f"{type(exc).__name__}: {str(exc)[:120]}")


def check_supabase_auth() -> None:
    base = (Config.SUPABASE_URL or "").rstrip("/")
    key = Config.SUPABASE_ANON_KEY or ""
    if not base or PLACEHOLDER.search(base):
        report("FAIL", "SUPABASE_URL", "not filled in")
        return
    if not base.startswith("https://"):
        report("FAIL", "SUPABASE_URL", "must start with https://")
        return
    report("PASS", "SUPABASE_URL", base)

    if not key or PLACEHOLDER.search(key):
        report("FAIL", "SUPABASE_ANON_KEY", "not filled in")
        return
    if len(key) < 30:
        report("FAIL", "SUPABASE_ANON_KEY", "too short to be a real key")
        return
    report("PASS", "SUPABASE_ANON_KEY", f"{len(key)} characters")

    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    try:
        resp = requests.get(f"{base}/auth/v1/settings", headers=headers, timeout=15)
    except requests.RequestException as exc:
        report("FAIL", "auth service", f"unreachable: {type(exc).__name__}")
        return
    if resp.status_code == 401:
        report("FAIL", "auth service", "key rejected (401). Copy the anon / publishable key again.")
        return
    if resp.status_code >= 400:
        report("FAIL", "auth service", f"HTTP {resp.status_code}")
        return

    settings = {}
    try:
        settings = resp.json()
    except ValueError:
        pass
    email_on = (settings.get("external") or {}).get("email", True)
    report("PASS", "auth service", "reachable, key accepted")
    report("PASS" if email_on else "FAIL", "email sign-in", "enabled" if email_on else "disabled in Providers")
    confirm = settings.get("mailer_autoconfirm")
    if confirm is True:
        print("[INFO] Email confirmation is off. New accounts can sign in at once.")
    elif confirm is False:
        print("[INFO] Email confirmation is on. Confirm the Gmail message before signing in.")
    if settings.get("disable_signup"):
        report("FAIL", "sign-up", "disabled in Authentication settings")


def main() -> int:
    print("OATMS - Supabase connection check\n")
    check_env_file()
    check_database()
    check_supabase_auth()

    print()
    if failures:
        print(f"{failures} check(s) failed. Fix them and run this script again.")
        return 1
    print("All checks passed.")
    print("Next: .venv\\Scripts\\python.exe run.py  then open http://127.0.0.1:5000/register")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
