"""Alert generation driven by real application events.

Every alert has a dedupe key. Running the scan repeatedly does not create
duplicates, and an open alert is resolved automatically when its condition
no longer applies.

The scan loads the flights, the runways and the existing alerts once, then
works in memory. It used to run one query per flight and one per runway, which
made the dashboard very slow on a remote database.
"""

from datetime import timedelta

from sqlalchemy import func

from ..models import ATCInstruction, Alert, Flight, Notam, Runway, WeatherRecord, utcnow


class _AlertStore:
    """Alert rows keyed by dedupe key, shared by the whole scan."""

    def __init__(self, db):
        self.db = db
        self.existing = {
            row.dedupe_key: row
            for row in db.query(Alert).filter(Alert.dedupe_key.isnot(None)).all()
        }
        self.created = 0

    def upsert(self, *, key: str, severity: str, category: str, title: str, message: str,
               flight_id: str | None = None) -> None:
        current = self.existing.get(key)
        if current:
            if (current.title, current.message, current.severity) != (title, message, severity):
                current.title = title
                current.message = message
                current.severity = severity
            if current.status == "resolved":
                current.status = "open"
                current.resolved_at = None
                current.is_read = False
            return
        alert = Alert(
            severity=severity,
            category=category,
            title=title,
            message=message,
            flight_id=flight_id,
            dedupe_key=key,
        )
        self.db.add(alert)
        self.existing[key] = alert
        self.created += 1

    def resolve_missing(self, active_keys: set[str]) -> int:
        closed = 0
        for key, alert in self.existing.items():
            if key not in active_keys and alert.status == "open":
                alert.status = "resolved"
                alert.resolved_at = utcnow()
                alert.resolved_by = "auto-monitor"
                closed += 1
        return closed


def scan(db) -> dict:
    """Re-evaluate simulation conditions. Returns a summary."""
    now = utcnow()
    keys: set[str] = set()

    flights = db.query(Flight).filter(Flight.archived.is_(False)).all()
    runways = db.query(Runway).order_by(Runway.ident).all()
    store = _AlertStore(db)

    for flight in flights:
        if flight.status == "delayed":
            key = f"delay:{flight.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="warning",
                category="schedule",
                title=f"Flight {flight.flight_no} is delayed",
                message=(
                    f"{flight.airline} {flight.flight_no} ({flight.origin} to {flight.destination}) "
                    f"is delayed. Review the slot and notify the departure or arrival stand."
                ),
                flight_id=flight.id,
            )
        if flight.status == "cancelled":
            key = f"cancel:{flight.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="critical",
                category="schedule",
                title=f"Flight {flight.flight_no} was cancelled",
                message=f"{flight.airline} {flight.flight_no} is cancelled. Release the assigned runway slot.",
                flight_id=flight.id,
            )
        if flight.direction == "departure" and flight.status in {"scheduled", "boarding", "delayed"} \
                and not flight.runway_id and flight.scheduled_departure \
                and now <= flight.scheduled_departure <= now + timedelta(hours=2):
            key = f"no-runway:{flight.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="warning",
                category="planning",
                title=f"{flight.flight_no} has no runway assigned",
                message="The departure slot is within two hours. Assign a runway or move the slot.",
                flight_id=flight.id,
            )
        if not flight.scheduled_departure and not flight.scheduled_arrival:
            key = f"missing-time:{flight.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="info",
                category="data-quality",
                title=f"{flight.flight_no} has no schedule time",
                message="Add a scheduled departure or arrival time so the flight appears on the timeline.",
                flight_id=flight.id,
            )

    for runway in runways:
        if runway.status == "closed":
            key = f"runway-closed:{runway.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="critical",
                category="runway",
                title=f"Runway {runway.ident} is closed",
                message="No allocation is possible on this runway. Reassign affected flights.",
            )
        elif runway.status == "maintenance":
            key = f"runway-maint:{runway.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="warning",
                category="runway",
                title=f"Runway {runway.ident} under maintenance",
                message="Capacity is reduced while the maintenance window is open.",
            )

    # Conflicting runway allocations (should never pass the allocation guard).
    busy = {
        runway_id: count
        for runway_id, count in (
            db.query(Flight.runway_id, func.count(Flight.id))
            .filter(
                Flight.runway_id.isnot(None),
                Flight.status.in_(["boarding", "taxiing", "landing", "approaching"]),
            )
            .group_by(Flight.runway_id)
            .all()
        )
    }
    for runway in runways:
        active = busy.get(runway.id, 0)
        if active > 1:
            key = f"runway-conflict:{runway.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="critical",
                category="runway",
                title=f"Runway {runway.ident} has {active} active flights",
                message="Release the runway and reallocate one of the flights to prevent a simulated conflict.",
            )

    weather = (
        db.query(WeatherRecord).order_by(WeatherRecord.observed_at.desc()).first()
    )
    if weather:
        if weather.visibility_km < 3 or weather.wind_speed_kt > 25:
            key = f"weather:{weather.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="warning",
                category="weather",
                title="Adverse weather conditions",
                message=(
                    f"Visibility {weather.visibility_km} km, wind {weather.wind_speed_kt} kt "
                    f"from {weather.wind_direction:03d}. Expect reduced arrival rate."
                ),
            )
        if weather.visibility_km < 1:
            key = f"weather-lowvis:{weather.id}"
            keys.add(key)
            store.upsert(
                key=key,
                severity="critical",
                category="weather",
                title="Low visibility operations",
                message="Visibility below 1 km. Simulated low visibility procedures suggested.",
            )

    active_notams = db.query(Notam).filter(Notam.is_active.is_(True), Notam.severity.in_(["warning", "critical"])).all()
    for notam in active_notams:
        key = f"notam:{notam.id}"
        keys.add(key)
        store.upsert(
            key=key,
            severity=notam.severity,
            category="notam",
            title=f"Simulated advisory {notam.reference}",
            message=notam.body[:400],
        )

    pending = (
        db.query(ATCInstruction)
        .filter(ATCInstruction.acknowledged.is_(False),
                ATCInstruction.created_at < now - timedelta(minutes=30))
        .all()
    )
    flight_numbers = {f.id: f.flight_no for f in flights}
    for item in pending[:20]:
        key = f"ack:{item.id}"
        keys.add(key)
        label = flight_numbers.get(item.flight_id, "A flight")
        store.upsert(
            key=key,
            severity="warning",
            category="atc",
            title=f"{label}: instruction not acknowledged",
            message=(
                f"A {item.category.replace('_', ' ')} issued by {item.controller_name or 'the controller'} "
                f"has not been acknowledged for more than 30 minutes."
            ),
            flight_id=item.flight_id,
        )

    resolved = store.resolve_missing(keys)
    db.flush()
    return {"created": store.created, "resolved": resolved, "open": db.query(Alert).filter(Alert.status == "open").count()}


def unread_count(db) -> int:
    return db.query(Alert).filter(Alert.is_read.is_(False), Alert.status == "open").count()


def open_alerts(db, limit: int = 50):
    return (
        db.query(Alert)
        .filter(Alert.status == "open")
        .order_by(Alert.is_read.asc(), Alert.created_at.desc())
        .limit(limit)
        .all()
    )
