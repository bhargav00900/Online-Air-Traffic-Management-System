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
