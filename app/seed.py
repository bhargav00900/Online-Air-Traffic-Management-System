"""Professional demonstration dataset for OATMS.

Every record is fictional and clearly labelled as demonstration data.
Run with:  flask --app wsgi seed --force
"""

from datetime import timedelta

from .auth import hash_password
from .constants import INSTRUCTION_CATEGORIES
from .models import (
    ATCInstruction,
    ActivityLog,
    Airport,
    Alert,
    Flight,
    Notam,
    Profile,
    ReportHistory,
    Runway,
    RunwayAllocation,
    UserPreference,
    WeatherRecord,
    utcnow,
)
from .services.alerts import scan

BASE_AIRPORT = "PBLX"

AIRPORTS = [
    ("PBLX", "PBL", "PBL Skyport International", "Coimbatore", "India"),
    ("DEL", "DEL", "Indira Gandhi International", "Delhi", "India"),
    ("BOM", "BOM", "Chhatrapati Shivaji Maharaj", "Mumbai", "India"),
    ("BLR", "BLR", "Kempegowda International", "Bengaluru", "India"),
    ("MAA", "MAA", "Chennai International", "Chennai", "India"),
    ("HYD", "HYD", "Rajiv Gandhi International", "Hyderabad", "India"),
    ("SIN", "SIN", "Changi International", "Singapore", "Singapore"),
    ("DXB", "DXB", "Dubai International", "Dubai", "UAE"),
    ("LHR", "LHR", "Heathrow", "London", "United Kingdom"),
    ("HND", "HND", "Tokyo Haneda", "Tokyo", "Japan"),
    ("SYD", "SYD", "Sydney Kingsford Smith", "Sydney", "Australia"),
    ("COK", "COK", "Cochin International", "Kochi", "India"),
]

RUNWAYS = [
    ("09L", 3810, "Asphalt", True, "available", None, "Primary departure runway, clear conditions."),
    ("09R", 3200, "Asphalt", True, "occupied", "OA418", "Occupied for departure roll."),
    ("14", 2600, "Concrete", False, "reserved", None, "Reserved for the next arrival sequence."),
    ("32", 2450, "Asphalt", True, "maintenance", None, "Simulated paving inspection until 18:00 UTC."),
    ("05", 1980, "Concrete", False, "closed", None, "Closed for training exercise."),
]

def _infer_status(direction: str, dep_offset: int, arr_offset: int, remarks: str = "") -> str:
    """Derive a sensible simulation status for compact demo rows."""
    text = (remarks or "").lower()
    if "cancelled" in text:
        return "cancelled"
    if "divert" in text:
        return "diverted"
    if "delayed" in text or "late crew" in text:
        return "delayed"
    if direction == "arrival":
        if arr_offset <= -90:
            return "landed"
        if arr_offset <= -30:
            return "in_air"
        if arr_offset <= 20:
            return "approaching"
        return "scheduled"
    if dep_offset <= -120:
        return "in_air"
    if dep_offset <= -20:
        return "in_air"
    if dep_offset <= 0:
        return "departed"
    if dep_offset <= 15:
        return "taxiing"
    if dep_offset <= 40:
        return "boarding"
    return "scheduled"


# flight_no, airline, aircraft, origin, destination, direction, [status],
# departure offset (minutes from now), arrival offset, gate, runway, altitude, speed, remarks
DEMO_FLIGHTS = [
    ("OA418", "Orion Atlantic", "A320", BASE_AIRPORT, "DEL", "departure", "boarding", 20, 220, "A12", "09R", 0, 0, "Boarding in progress. Slot confirmed."),
    ("NB237", "Nimbus Air", "B738", BASE_AIRPORT, "BOM", "departure", "taxiing", 5, 130, "B04", "09L", 0, 14, "Taxiing to holding point via taxiway Bravo."),
    ("VG905", "Vega Regional", "AT72", "BLR", BASE_AIRPORT, "arrival", -140, -40, "C02", "14", 8000, 210, "On approach, expect ILS runway 14."),
    ("CC112", "Cirrus Connect", "A321", BASE_AIRPORT, "SIN", "departure", 95, 330, "A07", None, 0, 0, "Crew briefing complete, awaiting slot."),
    ("PC730", "Polaris Cargo", "B77F", "DXB", BASE_AIRPORT, "arrival", -200, -75, "D01", "09L", 3200, 180, "Cargo rotation, heavy wake separation."),
    ("AW554", "Aurora Wings", "E195", BASE_AIRPORT, "MAA", "departure", 45, 150, "B09", None, 0, 0, "Fuel load complete."),
    ("OA120", "Orion Atlantic", "A320", "DEL", BASE_AIRPORT, "arrival", -260, -180, "A03", None, 0, 0, "Landed and on stand."),
    ("NB884", "Nimbus Air", "B738", BASE_AIRPORT, "LHR", "departure", -300, 480, "B11", None, 0, 0, "Departed on time, climb to FL360."),
    ("VG221", "Vega Regional", "AT72", "COK", BASE_AIRPORT, "arrival", -120, -25, "C05", None, 0, 0, "Holding for sequencing."),
    ("CC339", "Cirrus Connect", "A320", "HYD", BASE_AIRPORT, "arrival", -75, 15, "C07", "09L", 11000, 250, "Descending, expect runway 09L."),
    ("PC118", "Polaris Cargo", "B744", BASE_AIRPORT, "HND", "departure", 140, 520, "D02", None, 0, 0, "Awaiting slot from flow control."),
    ("AW077", "Aurora Wings", "E195", "SIN", BASE_AIRPORT, "arrival", -30, 60, "C09", None, 0, 0, "Diversion candidate due to weather."),
    ("OA612", "Orion Atlantic", "A321", BASE_AIRPORT, "BLR", "departure", 15, 105, "A15", None, 0, 0, "Delayed by late inbound aircraft."),
    ("NB449", "Nimbus Air", "B738", "BOM", BASE_AIRPORT, "arrival", -420, -300, "B03", None, 0, 0, "Completed rotation."),
    ("VG330", "Vega Regional", "AT76", BASE_AIRPORT, "COK", "departure", "cancelled", 55, 145, "C11", None, 0, 0, "Simulated cancelled sector, crew unavailable."),
    ("CC701", "Cirrus Connect", "A320", "SIN", BASE_AIRPORT, "arrival", -90, 30, "C14", None, 12000, 265, "Oceanic entry complete."),
    ("PC902", "Polaris Cargo", "B77F", BASE_AIRPORT, "SYD", "departure", 180, 620, "D05", None, 0, 0, "Long haul, awaiting slot."),
    ("AW218", "Aurora Wings", "E190", "MAA", BASE_AIRPORT, "arrival", -15, 85, "C16", None, 0, 0, "Diverted to alternate due to runway closure."),
    ("OA905", "Orion Atlantic", "A320", BASE_AIRPORT, "DEL", "departure", -35, 165, "A18", "09L", 34000, 480, "Airborne, climbing to cruise."),
    ("NB550", "Nimbus Air", "B739", "LHR", BASE_AIRPORT, "arrival", -480, -330, "B05", None, 0, 0, "Turnaround complete."),
    ("VG118", "Vega Regional", "AT72", BASE_AIRPORT, "HYD", "departure", 70, 210, "C03", None, 0, 0, "Baggage loading."),
    ("CC450", "Cirrus Connect", "A321", "TOKYO", BASE_AIRPORT, "arrival", -55, 95, "C18", None, 0, 0, "Scheduled arrival, slot held."),
    ("AW640", "Aurora Wings", "E195", BASE_AIRPORT, "SIN", "departure", 210, 450, "B15", None, 0, 0, "Night slot provisional."),
    ("OA233", "Orion Atlantic", "A320", "COK", BASE_AIRPORT, "arrival", -10, 110, "A20", None, 0, 0, "Late crew report, delay expected."),
    ("NB301", "Nimbus Air", "B738", BASE_AIRPORT, "BOM", "departure", 30, 180, "B07", None, 0, 0, "Ready for pushback."),
    ("VG808", "Vega Regional", "AT72", "DXB", BASE_AIRPORT, "arrival", -240, -110, "C20", None, 0, 0, "Completed, stand released."),
    ("CC995", "Cirrus Connect", "A320", BASE_AIRPORT, "BLR", "departure", 125, 260, "C22", None, 0, 0, "Awaiting catering."),
    ("PC240", "Polaris Cargo", "B77F", "HND", BASE_AIRPORT, "arrival", -320, -190, "D06", None, 0, 0, "Cargo documentation checked."),
    ("OA777", "Orion Atlantic", "A321", "HYD", BASE_AIRPORT, "arrival", -700, -600, "A22", None, 0, 0, "Sector closed."),
    ("AW902", "Aurora Wings", "E190", BASE_AIRPORT, "MAA", "departure", 260, 360, "B18", None, 0, 0, "Positioning flight."),
    ("NB662", "Nimbus Air", "B738", "SIN", BASE_AIRPORT, "arrival", 150, 330, "C24", None, 0, 0, "Overnight sector, scheduled."),
    ("CC218", "Cirrus Connect", "A321", BASE_AIRPORT, "LHR", "departure", 320, 780, "A24", None, 0, 0, "Long haul, provisional slot."),
    ("VG441", "Vega Regional", "AT76", "BOM", BASE_AIRPORT, "arrival", -180, -60, "C26", None, 0, 0, "Short sector complete."),
    ("OA050", "Orion Atlantic", "A320", BASE_AIRPORT, "COK", "departure", 85, 175, "A26", None, 0, 0, "Awaiting final load sheet."),
    ("AW330", "Aurora Wings", "E195", "BLR", BASE_AIRPORT, "arrival", -400, -260, "C28", None, 0, 0, "Standby status, slot open."),
    # Historical sectors so the seven day activity chart has real history.
    ("OA101", "Orion Atlantic", "A320", "DEL", BASE_AIRPORT, "arrival", "landed", -1500, -1440, "A04", None, 0, 0, "Completed sector, previous day."),
    ("NB210", "Nimbus Air", "B738", BASE_AIRPORT, "BOM", "departure", "landed", -1680, -1560, "B02", None, 0, 0, "Completed rotation."),
    ("VG214", "Vega Regional", "AT72", "COK", BASE_AIRPORT, "arrival", "landed", -2900, -2840, "C04", None, 0, 0, "Completed sector two days ago."),
    ("CC314", "Cirrus Connect", "A321", BASE_AIRPORT, "SIN", "departure", "landed", -3040, -2700, "A09", None, 0, 0, "Completed long sector."),
    ("PC410", "Polaris Cargo", "B77F", "DXB", BASE_AIRPORT, "arrival", "landed", -4300, -4200, "D03", None, 0, 0, "Cargo rotation completed."),
    ("AW512", "Aurora Wings", "E195", BASE_AIRPORT, "MAA", "departure", "cancelled", -4400, -4300, "B06", None, 0, 0, "Cancelled before departure, crew unavailable."),
    ("OA620", "Orion Atlantic", "A321", "BLR", BASE_AIRPORT, "arrival", "landed", -5800, -5700, "A11", None, 0, 0, "Completed sector four days ago."),
    ("NB731", "Nimbus Air", "B738", BASE_AIRPORT, "HYD", "departure", "landed", -6000, -5900, "B12", None, 0, 0, "Completed rotation."),
    ("CC840", "Cirrus Connect", "A320", "SIN", BASE_AIRPORT, "arrival", "landed", -7200, -7100, "C12", None, 0, 0, "Completed overnight sector."),
    ("VG905", "Vega Regional", "AT76", BASE_AIRPORT, "COK", "departure", "landed", -7450, -7300, "C15", None, 0, 0, "Completed sector five days ago."),
    ("OA950", "Orion Atlantic", "A320", BASE_AIRPORT, "DEL", "departure", "landed", -8600, -8450, "A14", None, 0, 0, "Completed sector six days ago."),
    ("PC961", "Polaris Cargo", "B744", "HND", BASE_AIRPORT, "arrival", "landed", -8800, -8700, "D04", None, 0, 0, "Cargo rotation completed."),
]

INSTRUCTIONS = [
    ("OA418", "departure_clearance", "Cleared to DEL via flight plan route, climb FL320, squawk 4701.", "Simulated clearance only."),
    ("NB237", "taxi_instruction", "Taxi to holding point runway 09L via Alpha, Bravo.", "Cross runway 09R after clearance."),
    ("VG905", "landing_clearance", "Cleared ILS approach runway 14, report established.", "Traffic spacing 6 NM."),
    ("PC730", "runway_assignment", "Expect runway 09L, vacate via Charlie.", "Heavy category."),
    ("CC339", "hold_position", "Hold position, traffic on short final.", None),
    ("OA905", "departure_clearance", "Runway 09L, line up and wait.", "Trending airspeed check."),
    ("AW077", "standby", "Standby for sequencing, expect hold at waypoint DELTA.", "Weather cell to the west."),
    ("CC701", "general", "Contact approach on 119.450, good day.", None),
    ("NB301", "taxi_instruction", "Pushback approved, face north on stand B07.", None),
    ("VG221", "landing_clearance", "Cleared visual approach runway 14, maintain 160 kt until 5 NM.", "Pilot reported runway in sight."),
]


def is_seeded(db) -> bool:
    return db.query(Profile).count() > 0 or db.query(Flight).count() > 0


def seed_demo(db, force: bool = False) -> str:
    if is_seeded(db) and not force:
        return "Database already contains data, demo seed skipped."

    if force:
        # Children first so foreign keys stay valid.
        for model in (Alert, RunwayAllocation, ATCInstruction, Flight, Runway, Notam,
                      WeatherRecord, ActivityLog, ReportHistory):
            db.query(model).delete()
        db.query(Airport).delete()
        db.flush()

    now = utcnow()

    # --- Airports -----------------------------------------------------------
    for icao, iata, name, city, country in AIRPORTS:
        if not db.query(Airport).filter(Airport.icao == icao).first():
            db.add(Airport(icao=icao, iata=iata, name=name, city=city, country=country))

    # --- Demo accounts ------------------------------------------------------
    demo_users = [
        ("admin01", "oatms.admin@gmail.com", "Demo Administrator", "admin"),
        ("ctrl2026", "oatms.controller@gmail.com", "Demo Controller", "controller"),
        ("tower42", "oatms.tower@gmail.com", "Tower Controller", "controller"),
    ]
    admin = db.query(Profile).filter(Profile.username == "admin01").first()
    for username, email, full_name, role in demo_users:
        if db.query(Profile).filter(Profile.username == username).first():
            continue
        profile = Profile(
            username=username,
            email=email,
            full_name=full_name,
            role=role,
            auth_provider="local",
            password_hash=hash_password("Oatms2026!"),
        )
        db.add(profile)
        db.flush()
        db.add(UserPreference(user_id=profile.id, theme="dark"))
        if username == "admin01":
            admin = profile

    controller = db.query(Profile).filter(Profile.username == "ctrl2026").first()
    db.flush()

    def by_username(name):
        return db.query(Profile).filter(Profile.username == name).first()

    admin = admin or by_username("admin01")
    controller = controller or by_username("ctrl2026")

    # --- Runways ------------------------------------------------------------
    runway_objs = {}
    for ident, length, surface, ils, status, assigned_no, remarks in RUNWAYS:
        runway = Runway(
            ident=ident,
            length_m=length,
            width_m=45,
            surface=surface,
            ils_equipped=ils,
            status=status,
            remarks=remarks,
            allocated_at=now - timedelta(minutes=12) if status in {"occupied", "reserved"} else None,
        )
        db.add(runway)
        runway_objs[ident] = runway
    db.flush()

    # --- Flights ------------------------------------------------------------
    for raw in DEMO_FLIGHTS:
        if len(raw) == 13:
            raw = raw[:6] + (_infer_status(raw[5], raw[6], raw[7], raw[12]),) + raw[6:]
        (flight_no, airline, aircraft, origin, dest, direction, status, dep_off, arr_off,
         gate, runway_ident, altitude, speed, remarks) = raw
        if db.query(Flight).filter(Flight.flight_no == flight_no).first():
            continue
        scheduled_dep = now + timedelta(minutes=dep_off)
        scheduled_arr = now + timedelta(minutes=arr_off)
        actual_dep = None
        actual_arr = None
        if status in {"departed", "in_air", "approaching", "landing", "landed"}:
            actual_dep = scheduled_dep + timedelta(minutes=4)
        if status == "landed":
            actual_arr = scheduled_arr + timedelta(minutes=2)
        flight = Flight(
            flight_no=flight_no,
            airline=airline,
            aircraft_type=aircraft,
            origin=origin,
            destination=dest,
            direction=direction,
            scheduled_departure=scheduled_dep,
            scheduled_arrival=scheduled_arr,
            actual_departure=actual_dep,
            actual_arrival=actual_arr,
            runway_id=runway_objs[runway_ident].id if runway_ident in runway_objs else None,
            gate=gate,
            altitude_ft=altitude,
            speed_kts=speed,
            status=status,
            remarks=remarks,
            is_demo=True,
            created_by=(admin.id if admin else None),
        )
        db.add(flight)
    db.flush()

    # Link the two allocated runways to their flights.
    for ident, flight_no in (("09R", "OA418"), ("14", "VG905")):
        flight = db.query(Flight).filter(Flight.flight_no == flight_no).first()
        runway = runway_objs.get(ident)
        if flight and runway:
            runway.assigned_flight_id = flight.id
            flight.runway_id = runway.id
            db.add(
                RunwayAllocation(
                    runway_id=runway.id,
                    flight_id=flight.id,
                    allocated_by=controller.id if controller else None,
                    allocated_by_name=controller.full_name if controller else "System",
                    allocated_at=now - timedelta(minutes=12),
                    status="active",
                    remarks="Seeded demonstration allocation.",
                )
            )

    # --- ATC instructions ---------------------------------------------------
    for index, (flight_no, category, text, remarks) in enumerate(INSTRUCTIONS):
        flight = db.query(Flight).filter(Flight.flight_no == flight_no).first()
        if not flight:
            continue
        if db.query(ATCInstruction).filter(ATCInstruction.flight_id == flight.id,
                                           ATCInstruction.category == category).first():
            continue
        db.add(
            ATCInstruction(
                flight_id=flight.id,
                controller_id=controller.id if controller else None,
                controller_name=controller.full_name if controller else "System",
                category=category if category in INSTRUCTION_CATEGORIES else "general",
                instruction=text,
                remarks=remarks,
                acknowledged=index % 3 == 0,
                acknowledged_at=now - timedelta(minutes=20) if index % 3 == 0 else None,
                created_at=now - timedelta(minutes=8 + index * 7),
            )
        )

    # --- Weather ------------------------------------------------------------
    if not db.query(WeatherRecord).first():
        db.add(
            WeatherRecord(
                airport_code=BASE_AIRPORT,
                temperature_c=27.4,
                wind_speed_kt=28,
                wind_direction=245,
                visibility_km=2.8,
                humidity_pct=68,
                pressure_hpa=1006,
                conditions="Shallow fog, broken cloud at 1,200 ft",
                advisory="Simulated advisory: reduced arrival rate expected. Not for real operations.",
                source="simulated",
                observed_at=now - timedelta(minutes=9),
                recorded_by=controller.id if controller else None,
            )
        )
        db.add(
            WeatherRecord(
                airport_code=BASE_AIRPORT,
                temperature_c=29.1,
                wind_speed_kt=12,
                wind_direction=230,
                visibility_km=9.5,
                humidity_pct=54,
                pressure_hpa=1009,
                conditions="Few clouds",
                advisory="Earlier observation used for comparison.",
                source="simulated",
                observed_at=now - timedelta(hours=3),
                recorded_by=controller.id if controller else None,
            )
        )

    # --- NOTAMs (simulated advisories) --------------------------------------
    if not db.query(Notam).first():
        notam_rows = [
            ("PBLX-A-0001", "runway", "warning", "Runway 32 paving inspection until 18:00 UTC. Arrivals to use runway 14."),
            ("PBLX-A-0002", "lighting", "info", "Approach lighting runway 09L at 80 percent intensity for the training exercise."),
            ("PBLX-A-0003", "apron", "warning", "Stand D03 closed. Cargo aircraft to use stand D05 until further notice."),
            ("PBLX-A-0004", "navigation", "critical", "Simulated VOR PBL unavailable. RNAV procedures only for the exercise."),
        ]
        for reference, category, severity, body in notam_rows:
            db.add(
                Notam(
                    airport_code=BASE_AIRPORT,
                    reference=reference,
                    category=category,
                    severity=severity,
                    body=body,
                    starts_at=now - timedelta(hours=5),
                    ends_at=now + timedelta(hours=9),
                    is_active=True,
                    created_by=admin.id if admin else None,
                )
            )

    # --- Activity history ---------------------------------------------------
    if not db.query(ActivityLog).first():
        entries = [
            (admin, "seed", "system", "Demonstration dataset loaded."),
            (controller, "flight.status", "flight", "NB237 moved to Taxiing."),
            (controller, "runway.allocate", "runway", "Runway 09R allocated to OA418."),
            (admin, "instruction.create", "atc_instruction", "Departure clearance issued for OA418."),
            (controller, "weather.observe", "weather", "New simulated observation recorded."),
            (admin, "notam.create", "notam", "Simulated advisory PBLX-A-0004 published."),
        ]
        for index, (user, action, entity, details) in enumerate(entries):
            db.add(
                ActivityLog(
                    actor_id=user.id if user else None,
                    actor_name=user.username if user else "system",
                    action=action,
                    entity_type=entity,
                    details=details,
                    created_at=now - timedelta(minutes=15 + index * 22),
                )
            )

    if not db.query(ReportHistory).first():
        db.add(
            ReportHistory(
                generated_by=admin.id if admin else None,
                generated_by_name=admin.full_name if admin else "System",
                report_type="daily",
                filters_json='{"preset": "daily"}',
                record_count=len(DEMO_FLIGHTS),
                filename="oatms-daily-activity-demo.pdf",
                created_at=now - timedelta(hours=2),
            )
        )

    db.flush()
    scan(db)
    return "Demonstration dataset created."
