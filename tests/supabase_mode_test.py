"""Exercise the cloud sign-up / sign-in / profile flow against a stubbed Supabase.

AUTH_MODE=supabase is what the hosted build runs. This test starts the stub in
tests/stub_supabase.py, points the app at it and drives the real Flask routes.

Usage:  .venv/Scripts/python.exe tests/supabase_mode_test.py
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from stub_supabase import ANON_KEY, SupabaseStub  # noqa: E402

TEMP_DB = Path(tempfile.gettempdir()) / "oatms_supabase_test.db"
for suffix in ("", "-wal", "-shm"):
    candidate = Path(str(TEMP_DB) + suffix)
    if candidate.exists():
        candidate.unlink()

STUB = SupabaseStub(profiles_db=str(TEMP_DB))
BASE_URL = STUB.start()

# Must be set before app.config is imported: the Supabase client reads Config.
os.environ["AUTH_MODE"] = "supabase"
os.environ["SUPABASE_URL"] = BASE_URL
os.environ["SUPABASE_ANON_KEY"] = ANON_KEY
os.environ["SEED_DEMO_DATA"] = "0"
os.environ["APP_BASE_URL"] = "http://127.0.0.1:5000"

from app import create_app, supabase_auth  # noqa: E402
from app.config import Config  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.models import ActivityLog, Profile  # noqa: E402

supabase_auth.Config.SUPABASE_URL = BASE_URL
supabase_auth.Config.SUPABASE_ANON_KEY = ANON_KEY


class SupaConfig(Config):
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{TEMP_DB.as_posix()}"
    AUTH_MODE = "supabase"
    SUPABASE_URL = BASE_URL
    SUPABASE_ANON_KEY = ANON_KEY
    APP_BASE_URL = "http://127.0.0.1:5000"
    COOKIE_SECURE = False
    SEED_DEMO_DATA = False
    TESTING = True
    SECRET_KEY = "supabase-mode-test-secret"


passed = 0
failed: list[str] = []


def check(name: str, condition, detail="") -> None:
    global passed
    if condition:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed.append(name)
        print(f"  FAIL  {name}  {detail}")


def csrf_headers(client, path: str = "/login") -> dict:
    html = client.get(path, follow_redirects=True).get_data(as_text=True)
    match = re.search(r'data-csrf="([^"]+)"', html)
    return {"X-CSRF-Token": match.group(1)} if match else {}


def login(client, identifier: str, password: str):
    """Sign in the way the browser does: load the page, then post the form."""
    headers = csrf_headers(client, "/login")
    return client.post("/api/auth/login", json={"identifier": identifier, "password": password}, headers=headers)


def profile_rows(app) -> list[dict]:
    with app.app_context():
        with session_scope() as db:
            return [
                {
                    "id": p.id,
                    "username": p.username,
                    "email": p.email,
                    "role": p.role,
                    "auth_provider": p.auth_provider,
                    "is_active": p.is_active,
                }
                for p in db.query(Profile).all()
            ]


def set_active(app, username: str, active: bool) -> None:
    with app.app_context():
        with session_scope() as db:
            row = db.query(Profile).filter(Profile.username == username).first()
            row.is_active = active


def main() -> int:
    app = create_app(SupaConfig)
    check("App starts in supabase mode", app.config["AUTH_MODE"] == "supabase", app.config["AUTH_MODE"])

    client = app.test_client()
    headers = csrf_headers(client, "/register")

    print("\n== Registration ==")
    payload = {
        "full_name": "Aarav Sharma",
        "username": "captain01",
        "email": "captain.oatms@gmail.com",
        "password": "Runway2026",
        "confirm_password": "Runway2026",
    }
    response = client.post("/api/auth/register", json=payload, headers=headers)
    body = response.get_json() or {}
    check("Sign-up returns 200", response.status_code == 200, f"{response.status_code} {body}")
    check("Sign-up message shown", bool(body.get("message")), body)
    check("Sign-up redirects into the app", body.get("redirect") == "/dashboard", body.get("redirect"))

    rows = profile_rows(app)
    check("Exactly one profile row after sign-up", len(rows) == 1, rows)
    if rows:
        row = rows[0]
        expected_id = STUB.users["captain.oatms@gmail.com"]["id"].replace("-", "")
        check("Profile id matches the Supabase auth user id", row["id"] == expected_id, (row["id"], expected_id))
        check("New account gets the restricted role", row["role"] == "controller", row["role"])
        check("Profile records the auth provider", row["auth_provider"] == "supabase", row["auth_provider"])
    check("No duplicate row written through the REST API", STUB.rest_profile_writes == 0, STUB.rest_profile_writes)

    print("\n== Session after sign-up ==")
    response = client.get("/dashboard")
    check("Dashboard renders after sign-up", response.status_code == 200, response.status_code)
    response = client.get("/api/auth/me")
    me = (response.get_json() or {}).get("user") or {}
    check("Session resolves to the new profile", me.get("username") == "captain01", me)

    with client.session_transaction() as flask_session:
        check("Access token kept in the session", bool(flask_session.get("access_token")))
        check("Refresh token kept in the session", bool(flask_session.get("refresh_token")))
        flask_session["token_exp"] = 0

    before = STUB.refresh_calls
    client.get("/dashboard")
    check("Expired token is refreshed", STUB.refresh_calls == before + 1, (before, STUB.refresh_calls))

    print("\n== Sign-in ==")
    fresh = app.test_client()
    response = login(fresh, "captain01", "Wrong2026")
    error = (response.get_json() or {}).get("error", "")
    check("Wrong password rejected", response.status_code == 401, response.status_code)
    check("Error message is generic", "Incorrect username/email or password" in error, error)
    check("Error offers account creation", "Create a new account" in error, error)

    unknown = app.test_client()
    unknown_resp = login(unknown, "nobody999", "Wrong2026")
    unknown_error = (unknown_resp.get_json() or {}).get("error", "")
    check(
        "Unknown user error matches wrong-password message identically",
        unknown_resp.status_code == 401 and unknown_error == error,
        (unknown_resp.status_code, unknown_error, error),
    )

    response = login(fresh, "captain01", "Runway2026")
    check("Correct password accepted", response.status_code == 200, (response.status_code, response.get_json()))

    by_email = app.test_client()
    response = login(by_email, "captain.oatms@gmail.com", "Runway2026")
    check("Login by Gmail works", response.status_code == 200, (response.status_code, response.get_json()))

    print("\n== Duplicate accounts ==")
    other = app.test_client()
    dup_headers = csrf_headers(other, "/register")
    response = other.post(
        "/api/auth/register",
        json={**payload, "username": "captain02"},
        headers=dup_headers,
    )
    message = (response.get_json() or {}).get("error", "")
    check("Duplicate email rejected", response.status_code in (400, 409), response.status_code)
    check("Duplicate email message is friendly", "already exist" in message.lower(), message)
    response = other.post(
        "/api/auth/register",
        json={**payload, "email": "captain2.oatms@gmail.com"},
        headers=dup_headers,
    )
    message = (response.get_json() or {}).get("error", "")
    check("Duplicate username rejected", response.status_code == 409, response.status_code)
    check("Duplicate username message is clear", "already taken" in message.lower(), message)
    check("No extra profile rows from rejected sign-ups", len(profile_rows(app)) == 1, profile_rows(app))

    print("\n== Email confirmation required ==")
    STUB.require_confirmation = True
    pending = app.test_client()
    pending_headers = csrf_headers(pending, "/register")
    response = pending.post(
        "/api/auth/register",
        json={
            "full_name": "Meera Nair",
            "username": "tower07",
            "email": "tower.oatms@gmail.com",
            "password": "Tower2026",
            "confirm_password": "Tower2026",
        },
        headers=pending_headers,
    )
    body = response.get_json() or {}
    check("Unconfirmed sign-up returns 200", response.status_code == 200, (response.status_code, body))
    check("Unconfirmed sign-up asks for inbox check", "inbox" in body.get("message", "").lower(), body)
    check("Profile row created for the unconfirmed user", len(profile_rows(app)) == 2, profile_rows(app))

    response = login(pending, "tower07", "Tower2026")
    message = (response.get_json() or {}).get("error", "")
    check("Unconfirmed sign-in refused", response.status_code == 401, response.status_code)
    check("Unconfirmed message explains the email step", "confirm your email" in message.lower(), message)
    check(
        "Unconfirmed message omits unrelated sign-up hint",
        "create a new account" not in message.lower(),
        message,
    )

    STUB.users["tower.oatms@gmail.com"]["confirmed"] = True
    response = login(pending, "tower07", "Tower2026")
    check("Sign-in works after confirmation", response.status_code == 200, (response.status_code, response.get_json()))

    print("\n== Restricted role ==")
    response = pending.get("/users")
    check("Controller cannot open user management", response.status_code in (302, 403), response.status_code)
    response = pending.patch(
        "/api/users/someone", json={"role": "admin"}, headers=csrf_headers(pending, "/alerts")
    )
    check("Controller cannot change roles", response.status_code == 403, response.status_code)

    print("\n== Disabled account ==")
    set_active(app, "captain01", False)
    blocked = app.test_client()
    response = login(blocked, "captain01", "Runway2026")
    message = (response.get_json() or {}).get("error", "")
    check("Disabled account refused", response.status_code == 403, response.status_code)
    check("Disabled message mentions an administrator", "administrator" in message.lower(), message)
    set_active(app, "captain01", True)

    print("\n== Password recovery ==")
    recovery = app.test_client()
    recovery_headers = csrf_headers(recovery, "/forgot-password")
    response = recovery.post("/api/auth/forgot", json={"email": "captain.oatms@gmail.com"}, headers=recovery_headers)
    body = response.get_json() or {}
    check("Recovery request accepted", response.status_code == 200, response.status_code)
    check("Recovery answer is generic", "If an account exists" in body.get("message", ""), body)
    check("Supabase recovery call reached the stub", len(STUB.recoveries) == 1, STUB.recoveries)
    if STUB.recoveries:
        check(
            "Recovery link points at the reset page",
            STUB.recoveries[0]["redirect_to"].endswith("/reset-password"),
            STUB.recoveries[0],
        )

    print("\n== Password change ==")
    changer = app.test_client()
    check("Password change client signs in", login(changer, "captain01", "Runway2026").status_code == 200)
    page = changer.get("/settings")
    match = re.search(r'data-csrf="([^"]+)"', page.get_data(as_text=True))
    session_header = {"X-CSRF-Token": match.group(1)} if match else {}
    response = changer.post(
        "/api/profile/password",
        json={"current_password": "Runway2026", "new_password": "Skyline2027", "confirm_password": "Skyline2027"},
        headers=session_header,
    )
    check("Password change succeeds through Supabase", response.status_code == 200, (response.status_code, response.get_json()))
    after = app.test_client()
    response = login(after, "captain01", "Runway2026")
    check("Old password no longer works", response.status_code == 401, response.status_code)
    response = login(after, "captain01", "Skyline2027")
    check("New password works", response.status_code == 200, (response.status_code, response.get_json()))
    with app.app_context():
        with session_scope() as db:
            pw_log = (
                db.query(ActivityLog)
                .filter(ActivityLog.action == "profile.password", ActivityLog.actor_name == "captain01")
                .first()
            )
            check("Password change in Supabase mode is audited", pw_log is not None)

    print("\n== Recovery token password update ==")
    access_tok = next(iter(STUB.access_tokens.keys()))
    reset_client = app.test_client()
    reset_headers = csrf_headers(reset_client, "/reset-password")
    reset_resp = reset_client.post(
        "/api/auth/reset",
        json={"access_token": access_tok, "password": "Runway2028", "confirm_password": "Runway2028"},
        headers=reset_headers,
    )
    check("Recovery access_token updates password", reset_resp.status_code == 200, reset_resp.get_json())
    check("Updated recovery password signs in", login(app.test_client(), "captain01", "Runway2028").status_code == 200)

    print("\n== Sign-up without the SQL trigger ==")
    STUB.create_trigger_profile = False
    STUB.require_confirmation = False
    plain = app.test_client()
    plain_headers = csrf_headers(plain, "/register")
    response = plain.post(
        "/api/auth/register",
        json={
            "full_name": "Rohit Verma",
            "username": "radar11",
            "email": "radar.oatms@gmail.com",
            "password": "Radar2026",
            "confirm_password": "Radar2026",
        },
        headers=plain_headers,
    )
    body = response.get_json() or {}
    check("Sign-up still works without the trigger", response.status_code == 200, (response.status_code, body))
    rows = profile_rows(app)
    check("Fallback creates exactly one profile", len(rows) == 3, rows)
    fallback = [r for r in rows if r["username"] == "radar11"]
    check("Fallback uses the Supabase auth user id", bool(fallback) and fallback[0]["id"] == STUB.users["radar.oatms@gmail.com"]["id"].replace("-", ""), fallback)

    print("\n== Unreachable service ==")
    STUB.stop()
    offline = app.test_client()
    response = login(offline, "captain01", "Skyline2027")
    message = (response.get_json() or {}).get("error", "")
    check("Network failure gives a clear message", response.status_code == 401, response.status_code)
    check("Network failure is not a crash", "unreachable" in message.lower(), message)

    print("\n" + "=" * 60)
    print(f"PASSED: {passed}   FAILED: {len(failed)}")
    if failed:
        for name in failed:
            print(f"  - {name}")
    print("=" * 60)
    return 0 if not failed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        STUB.stop()
