"""End-to-end smoke test for OATMS.

Runs against a throwaway SQLite database using the Flask test client.
Usage:  .venv/Scripts/python.exe tests/smoke_test.py
"""

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TEMP_DB = Path(tempfile.gettempdir()) / "oatms_smoke_test.db"
if TEMP_DB.exists():
    TEMP_DB.unlink()

os.environ.setdefault("SEED_DEMO_DATA", "1")

from app import create_app  # noqa: E402
from app.config import Config  # noqa: E402


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{TEMP_DB.as_posix()}"
    AUTH_MODE = "local"
    SEED_DEMO_DATA = True
    TESTING = True
    SECRET_KEY = "smoke-test-secret"


passed = 0
failed = []


def token(client, path="/dashboard"):
    html = client.get(path, follow_redirects=True).get_data(as_text=True)
    match = re.search(r'data-csrf="([^"]+)"', html)
    return match.group(1) if match else ""


def check(name, condition, detail=""):
    global passed
    if condition:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed.append(name)
        print(f"  FAIL  {name}  {detail}")


def main():
    app = create_app(TestConfig)
    client = app.test_client()

    print("\n== Authentication ==")
    response = client.get("/login")
    check("Login page renders", response.status_code == 200, response.status_code)
    html = response.get_data(as_text=True)
    token_match = re.search(r'data-csrf="([^"]+)"', html)
    check("CSRF token present on login page", bool(token_match))
    csrf = token_match.group(1) if token_match else ""
    headers = {"X-CSRF-Token": csrf}

    response = client.post("/api/auth/login", json={"identifier": "admin01", "password": "wrong-pass1"}, headers=headers)
    check("Bad password rejected", response.status_code == 401, response.status_code)
    body = response.get_json()
    check("Login error hides account existence", "Incorrect username/email or password" in body.get("error", ""))

    response = client.post("/api/auth/login", json={"identifier": "admin01", "password": "Oatms2026!"}, headers=headers)
    check("Admin login succeeds", response.status_code == 200, response.get_json())
    check("Login returns redirect", response.get_json().get("redirect") == "/dashboard")
    headers = {"X-CSRF-Token": token(client)}

    response = client.get("/api/auth/me")
    check("Session exposes current user", response.get_json().get("user", {}).get("role") == "admin")

    print("\n== Protected pages ==")
    pages = [
        "/dashboard", "/flights", "/arrivals", "/departures", "/runways", "/radar",
        "/instructions", "/weather", "/alerts", "/reports", "/activity", "/users", "/settings",
    ]
    for path in pages:
        response = client.get(path)
        text = response.get_data(as_text=True)
        check(f"GET {path}", response.status_code == 200 and "Traceback" not in text, response.status_code)

    print("\n== Dashboard data ==")
    data = client.get("/api/dashboard").get_json()
    check("Dashboard stats returned", data and data["ok"] and data["stats"]["total_flights"] >= 30,
          data["stats"] if data else None)
    check("Charts include 7 day series", len(data["charts"]["days"]) == 7)

    print("\n== Flight CRUD ==")
    payload = {
        "flight_no": "TST101", "airline": "Test Airlines", "aircraft_type": "A320",
        "origin": "PBLX", "destination": "DEL", "direction": "departure",
        "scheduled_departure": "2026-12-14T09:30", "scheduled_arrival": "2026-12-14T11:40",
        "gate": "T1", "status": "scheduled", "altitude_ft": 0, "speed_kts": 0,
    }
    response = client.post("/api/flights", json=payload, headers=headers)
    check("Create flight", response.status_code == 200, response.get_json())
    flight_id = response.get_json().get("flight", {}).get("id")

    response = client.post("/api/flights", json=payload, headers=headers)
    check("Duplicate flight number rejected", response.status_code == 422, response.status_code)

    bad = dict(payload, flight_no="TST102", origin="PBLX", destination="PBLX")
    response = client.post("/api/flights", json=bad, headers=headers)
    check("Same origin and destination rejected", response.status_code == 422)

    response = client.patch(f"/api/flights/{flight_id}", json=dict(payload, gate="T2"), headers=headers)
    check("Update flight", response.status_code == 200, response.get_json())

    response = client.patch(f"/api/flights/{flight_id}/status", json={"status": "boarding"}, headers=headers)
    check("Valid status transition", response.status_code == 200, response.get_json())
    response = client.patch(f"/api/flights/{flight_id}/status", json={"status": "landed"}, headers=headers)
    check("Invalid status transition rejected", response.status_code == 422, response.status_code)

    response = client.post("/api/flights", json={"flight_no": "AB", "airline": ""}, headers=headers)
    check("Invalid flight payload rejected", response.status_code == 422)

    print("\n== Runway allocation ==")
    runways = client.get("/runways").get_data(as_text=True)
    check("Runway page lists runways", "09L" in runways)
    with app.app_context():
        from app.db import session_scope
        from app.models import Flight, Runway

        with session_scope() as db:
            occupied = db.query(Runway).filter(Runway.ident == "09R").first()
            other = db.query(Flight).filter(Flight.flight_no == "TST101").first()
            occupied_id = occupied.id
            other_id = other.id
    response = client.post(f"/api/runways/{occupied_id}/allocate", json={"flight_id": other_id}, headers=headers)
    check("Conflicting allocation rejected", response.status_code == 409, response.get_json())
    check("Conflict message is explicit", "Conflict" in str(response.get_json().get("error")), response.get_json())

    response = client.post("/api/runways", json={"ident": "27", "length_m": 2800}, headers=headers)
    check("Create runway", response.status_code == 200, response.get_json())
    new_runway_id = response.get_json().get("runway", {}).get("id")
    response = client.post(f"/api/runways/{new_runway_id}/allocate", json={"flight_id": other_id}, headers=headers)
    check("Successful allocation", response.status_code == 200, response.get_json())
    response = client.post(f"/api/runways/{new_runway_id}/release", json={}, headers=headers)
    check("Release runway", response.status_code == 200, response.get_json())

    print("\n== ATC instructions ==")
    response = client.post("/api/instructions", json={
        "flight_id": flight_id, "category": "departure_clearance",
        "instruction": "Cleared to DEL via planned route, climb FL320.",
    }, headers=headers)
    check("Create instruction", response.status_code == 200, response.get_json())
    with app.app_context():
        from app.db import session_scope
        from app.models import ATCInstruction

        with session_scope() as db:
            instruction = db.query(ATCInstruction).order_by(ATCInstruction.created_at.desc()).first()
            instruction_id = instruction.id
    response = client.post(f"/api/instructions/{instruction_id}/acknowledge", json={"acknowledged": True}, headers=headers)
    check("Acknowledge instruction", response.status_code == 200, response.get_json())

    print("\n== Weather and alerts ==")
    response = client.post("/api/weather", json={
        "temperature_c": 22.5, "wind_speed_kt": 30, "wind_direction": 210, "visibility_km": 1.5,
        "humidity_pct": 70, "pressure_hpa": 1004, "conditions": "Fog",
        "advisory": "Simulated low visibility advisory.",
    }, headers=headers)
    check("Record weather observation", response.status_code == 200, response.get_json())

    response = client.post("/api/notams", json={
        "reference": "PBLX-T-9001", "severity": "warning", "category": "runway",
        "body": "Simulated taxiway closure for training.",
    }, headers=headers)
    check("Create advisory", response.status_code == 200, response.get_json())
    response = client.post("/api/notams", json={
        "reference": "PBLX-T-9001", "severity": "warning", "body": "Duplicate reference test.",
    }, headers=headers)
    check("Duplicate advisory reference rejected", response.status_code == 409, response.status_code)

    response = client.post("/api/alerts/scan", headers=headers)
    check("Alert scan runs", response.status_code == 200, response.get_json())
    alerts = client.get("/api/alerts?status=open").get_json()
    check("Alerts generated from events", alerts["alerts"] and len(alerts["alerts"]) > 0)
    severity_ok = all(a["severity"] in {"info", "warning", "critical"} for a in alerts["alerts"])
    check("Alert severities are valid", severity_ok)
    first_alert = alerts["alerts"][0]
    response = client.patch(f"/api/alerts/{first_alert['id']}", json={"status": "resolved"}, headers=headers)
    check("Resolve alert", response.status_code == 200, response.get_json())

    print("\n== Reports and PDF ==")
    response = client.get("/reports")
    check("Reports page renders", response.status_code == 200)
    response = client.get("/reports/pdf?preset=all")
    check("PDF content type", response.headers.get("Content-Type", "").startswith("application/pdf"),
          response.headers.get("Content-Type"))
    check("PDF payload starts with %PDF", response.data[:4] == b"%PDF")
    check("PDF has multiple objects", len(response.data) > 5000, len(response.data))
    disposition = response.headers.get("Content-Disposition", "")
    check("PDF filename is meaningful", "oatms-all-report-" in disposition, disposition)
    pages = response.data.count(b"/Type /Page")
    check("PDF contains pages", pages >= 1, pages)

    response = client.get("/reports/csv?preset=all")
    check("CSV export works", response.status_code == 200 and b"Flight,Airline" in response.data)

    print("\n== Authorisation ==")
    controller = app.test_client()
    login_page = controller.get("/login").get_data(as_text=True)
    controller_csrf = re.search(r'data-csrf="([^"]+)"', login_page).group(1)
    response = controller.post("/api/auth/login", json={"identifier": "ctrl2026", "password": "Oatms2026!"},
                               headers={"X-CSRF-Token": controller_csrf})
    check("Controller login", response.status_code == 200, response.get_json())
    controller_csrf = token(controller)
    response = controller.get("/users", follow_redirects=False)
    check("Controller blocked from user management", response.status_code == 302, response.status_code)
    response = controller.patch("/api/users/anything", json={"role": "admin"},
                                headers={"X-CSRF-Token": controller_csrf})
    check("Controller blocked from role API", response.status_code in {401, 403, 404}, response.status_code)
    response = controller.delete(f"/api/flights/{flight_id}", headers={"X-CSRF-Token": controller_csrf})
    check("Controller cannot delete flights", response.status_code == 403, response.status_code)
    response = controller.post("/api/alerts/scan", headers={"X-CSRF-Token": "wrong-token"})
    check("Bad CSRF token rejected", response.status_code == 400, response.status_code)

    print("\n== Registration rules ==")
    guest = app.test_client()
    guest_csrf = re.search(r'data-csrf="([^"]+)"', guest.get("/login").get_data(as_text=True)).group(1)
    response = guest.post("/api/auth/register", json={
        "full_name": "Test Guest", "username": "ab1", "email": "tester@gmail.com",
        "password": "Passw0rd!", "confirm_password": "Passw0rd!",
    }, headers={"X-CSRF-Token": guest_csrf})
    check("Short username rejected", response.status_code == 400 or response.status_code == 422)
    response = guest.post("/api/auth/register", json={
        "full_name": "Test Guest", "username": "guest2026", "email": "tester@yahoo.com",
        "password": "Passw0rd!", "confirm_password": "Passw0rd!",
    }, headers={"X-CSRF-Token": guest_csrf})
    check("Non-Gmail address rejected", response.status_code in {400, 422}
          and "gmail" in response.get_json()["error"].lower(), response.get_json())
    response = guest.post("/api/auth/register", json={
        "full_name": "Test Guest", "username": "admin01", "email": "guest2026@gmail.com",
        "password": "Passw0rd!", "confirm_password": "Passw0rd!",
    }, headers={"X-CSRF-Token": guest_csrf})
    check("Duplicate username rejected", response.status_code == 409, response.get_json())
    response = guest.post("/api/auth/register", json={
        "full_name": "Test Guest", "username": "guest2026", "email": "guest2026@gmail.com",
        "password": "short", "confirm_password": "short",
    }, headers={"X-CSRF-Token": guest_csrf})
    check("Weak password rejected", response.status_code in {400, 422}, response.get_json())
    response = guest.post("/api/auth/register", json={
        "full_name": "Test Guest", "username": "guest2026", "email": "guest2026@gmail.com",
        "password": "Passw0rd!", "confirm_password": "Passw0rd!",
    }, headers={"X-CSRF-Token": guest_csrf})
    check("Valid registration succeeds", response.status_code == 200, response.get_json())
    guest_csrf = token(guest)
    me = guest.get("/api/auth/me").get_json()
    check("New account has controller role", me.get("user", {}).get("role") == "controller", me)
    response = guest.get("/users", follow_redirects=False)
    check("New account cannot open admin page", response.status_code == 302)

    print("\n== Logout ==")
    admin_page = client.get("/dashboard").get_data(as_text=True)
    admin_csrf = re.search(r'data-csrf="([^"]+)"', admin_page).group(1)
    response = client.post("/logout", data={"csrf_token": admin_csrf}, follow_redirects=False)
    check("Logout redirects", response.status_code == 302)
    response = client.get("/dashboard", follow_redirects=False)
    check("Dashboard blocked after logout", response.status_code == 302)

    print("\n== Offline fallback ==")
    check("Health endpoint works", client.get("/healthz").status_code == 200)

    print("\n== Security & bug regressions ==")
    # 1. Global session lifetime must not be mutated per login.
    baseline_lifetime = app.permanent_session_lifetime
    rem_client = app.test_client()
    rem_csrf = re.search(r'data-csrf="([^"]+)"', rem_client.get("/login").get_data(as_text=True)).group(1)
    res_rem = rem_client.post(
        "/api/auth/login",
        json={"identifier": "admin01", "password": "Oatms2026!", "remember": True},
        headers={"X-CSRF-Token": rem_csrf},
    )
    check("Remember-me login succeeds", res_rem.status_code == 200)
    short_client = app.test_client()
    short_csrf = re.search(r'data-csrf="([^"]+)"', short_client.get("/login").get_data(as_text=True)).group(1)
    res_short = short_client.post(
        "/api/auth/login",
        json={"identifier": "ctrl2026", "password": "Oatms2026!", "remember": False},
        headers={"X-CSRF-Token": short_csrf},
    )
    check("Non-remember login succeeds", res_short.status_code == 200)
    check(
        "App permanent_session_lifetime stays unchanged",
        app.permanent_session_lifetime == baseline_lifetime,
        app.permanent_session_lifetime,
    )
    with rem_client.session_transaction() as s_rem:
        rem_exp = s_rem.get("expires_at", 0)
    with short_client.session_transaction() as s_short:
        short_exp = s_short.get("expires_at", 0)
        s_short["expires_at"] = 1  # force expiry
    check("Remember-me session outlives standard session", rem_exp - short_exp > 20 * 86400, (rem_exp, short_exp))
    check(
        "Expired session expires_at is rejected",
        short_client.get("/api/auth/me").status_code == 401,
    )

    # 2. UserPreference insertion bug & 12h time_format preference.
    rem_csrf = token(rem_client)
    # Remove the row right before PATCH /api/prefs so api_prefs handles the missing-row case directly.
    with app.app_context():
        from app.db import session_scope
        from app.models import Profile, UserPreference

        with session_scope() as db:
            adm = db.query(Profile).filter(Profile.username == "admin01").first()
            pref_row = db.get(UserPreference, adm.id)
            if pref_row:
                db.delete(pref_row)
    pref_resp = rem_client.patch(
        "/api/prefs",
        json={"theme": "light", "time_format": "12h"},
        headers={"X-CSRF-Token": rem_csrf},
    )
    check("PATCH /api/prefs creates missing preference row", pref_resp.status_code == 200, pref_resp.get_json())
    settings_html = rem_client.get("/settings").get_data(as_text=True)
    check("12h time format reflected in rendered timestamps", (" AM UTC" in settings_html or " PM UTC" in settings_html))
    rem_client.patch("/api/prefs", json={"theme": "dark", "time_format": "24h"}, headers={"X-CSRF-Token": rem_csrf})

    # 3. Flight modal runway conflict & synchronization (create, update, cancel release).
    with app.app_context():
        from app.db import session_scope
        from app.models import Runway

        with session_scope() as db:
            rw_free = db.query(Runway).filter(Runway.ident == "27").first()
            rw_occ = db.query(Runway).filter(Runway.ident == "09R").first()
            rw_free_id = rw_free.id
            rw_occ_id = rw_occ.id

    occ_create = rem_client.post(
        "/api/flights",
        json={
            "flight_no": "SYN101", "airline": "Sync Air", "aircraft_type": "A320",
            "origin": "PBLX", "destination": "DEL", "direction": "departure",
            "scheduled_departure": "2026-12-15T10:00", "scheduled_arrival": "2026-12-15T12:00",
            "runway_id": rw_occ_id, "status": "scheduled",
        },
        headers={"X-CSRF-Token": rem_csrf},
    )
    check("Creating flight on occupied runway rejected", occ_create.status_code in {409, 422}, occ_create.get_json())

    sync_create = rem_client.post(
        "/api/flights",
        json={
            "flight_no": "SYN102", "airline": "Sync Air", "aircraft_type": "A320",
            "origin": "PBLX", "destination": "DEL", "direction": "departure",
            "scheduled_departure": "2026-12-15T10:00", "scheduled_arrival": "2026-12-15T12:00",
            "runway_id": rw_free_id, "status": "scheduled",
        },
        headers={"X-CSRF-Token": rem_csrf},
    )
    check("Creating flight with free runway succeeds", sync_create.status_code == 200, sync_create.get_json())
    sync_id = (sync_create.get_json() or {}).get("flight", {}).get("id")
    with app.app_context():
        from app.db import session_scope
        from app.models import Runway, RunwayAllocation

        with session_scope() as db:
            rw = db.get(Runway, rw_free_id)
            alloc = db.query(RunwayAllocation).filter(
                RunwayAllocation.runway_id == rw_free_id, RunwayAllocation.status == "active"
            ).first()
            check("Create flight marks runway occupied and linked", rw.status == "occupied" and rw.assigned_flight_id == sync_id)
            check("Create flight creates active allocation row", alloc is not None and alloc.flight_id == sync_id)

    sync_clash = rem_client.post(
        "/api/flights",
        json={
            "flight_no": "SYN103", "airline": "Sync Air", "aircraft_type": "A320",
            "origin": "PBLX", "destination": "BOM", "direction": "departure",
            "scheduled_departure": "2026-12-15T10:05", "scheduled_arrival": "2026-12-15T11:50",
            "runway_id": rw_free_id, "status": "scheduled",
        },
        headers={"X-CSRF-Token": rem_csrf},
    )
    check("Second flight on same runway rejected", sync_clash.status_code in {409, 422}, sync_clash.get_json())

    cancel_resp = rem_client.patch(
        f"/api/flights/{sync_id}/status",
        json={"status": "cancelled"},
        headers={"X-CSRF-Token": rem_csrf},
    )
    check("Cancelling flight succeeds", cancel_resp.status_code == 200)
    with app.app_context():
        from app.db import session_scope
        from app.models import Runway

        with session_scope() as db:
            rw = db.get(Runway, rw_free_id)
            check("Cancelling flight releases assigned runway", rw.status == "available" and rw.assigned_flight_id is None)

    # 4. Read-only GET API endpoints & radar XSS escaping / status.
    check("GET /api/flights/<id> works", rem_client.get(f"/api/flights/{sync_id}").status_code == 200)
    check("GET /api/runways/<id>/allocations works", rem_client.get(f"/api/runways/{rw_free_id}/allocations").status_code == 200)
    check("GET /api/reports/history works", rem_client.get("/api/reports/history").status_code == 200)
    check("GET /api/auth/check-username works", rem_client.get("/api/auth/check-username?value=pilot2027").status_code == 200)
    check("GET /api/auth/check-email works", rem_client.get("/api/auth/check-email?value=pilot2027@gmail.com").status_code == 200)

    radar_js = (ROOT / "app" / "static" / "js" / "radar.js").read_text(encoding="utf-8")
    check("Radar JS escapes dynamic HTML", "function esc(" in radar_js and "esc(row[1])" in radar_js)
    check("Radar JS uses approaching status", "'approaching'" in radar_js and "'approach'" not in radar_js)

    # 5. Alerts partial unique index prevents duplicate dedupe_key rows.
    with app.app_context():
        from sqlalchemy.exc import IntegrityError
        from app.db import session_scope
        from app.models import Alert

        dup_blocked = False
        try:
            with session_scope() as db:
                db.add(Alert(severity="info", category="test", title="A", message="A", dedupe_key="test:dup"))
                db.flush()
                db.add(Alert(severity="info", category="test", title="B", message="B", dedupe_key="test:dup"))
                db.flush()
        except IntegrityError:
            dup_blocked = True
        check("Duplicate alert dedupe_key blocked by unique index", dup_blocked)

    # 6. Spoofed X-Forwarded-For header does not bypass login rate limit when PROXY_FIX_COUNT=0.
    from app.rate_limit import clear as clear_rate_limit

    clear_rate_limit("login:127.0.0.1")
    spoof = app.test_client()
    spoof_csrf = re.search(r'data-csrf="([^"]+)"', spoof.get("/login").get_data(as_text=True)).group(1)
    rate_limited = False
    for attempt in range(10):
        r = spoof.post(
            "/api/auth/login",
            json={"identifier": "admin01", "password": "wrong-password"},
            headers={"X-CSRF-Token": spoof_csrf, "X-Forwarded-For": f"203.0.113.{attempt + 10}"},
        )
        if r.status_code == 429:
            rate_limited = True
            break
    check("Spoofed X-Forwarded-For cannot bypass login rate limit", rate_limited)
    clear_rate_limit("login:127.0.0.1")

    # 7. No-JS POST /login rejects missing CSRF and accepts valid CSRF.
    nojs = app.test_client()
    nojs_html = nojs.get("/login").get_data(as_text=True)
    nojs_csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', nojs_html).group(1)
    bad_nojs = nojs.post("/login", data={"identifier": "admin01", "password": "Oatms2026!"}, follow_redirects=False)
    check("No-JS login rejects missing CSRF token", bad_nojs.status_code == 302 and "/login" in bad_nojs.location)
    ok_nojs = nojs.post(
        "/login",
        data={"identifier": "admin01", "password": "Oatms2026!", "csrf_token": nojs_csrf},
        follow_redirects=False,
    )
    check("No-JS login accepts valid CSRF token", ok_nojs.status_code == 302 and "/dashboard" in ok_nojs.location)

    print("\n" + "=" * 60)
    print(f"PASSED: {passed}   FAILED: {len(failed)}")
    if failed:
        for name in failed:
            print("  -", name)
        return 1
    return 0


if __name__ == "__main__":
    code = main()
    from sqlalchemy.pool import QueuePool

    sys.exit(code)
