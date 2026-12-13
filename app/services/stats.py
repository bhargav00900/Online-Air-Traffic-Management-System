"""Dashboard statistics, calculated from live database records."""

from collections import Counter
from datetime import timedelta

from sqlalchemy import func, select

from ..constants import ACTIVE_STATUSES, STATUS_LABELS
from ..models import (
    ATCInstruction,
    ActivityLog,
    Alert,
    Flight,
    Notam,
    Profile,
    Runway,
    WeatherRecord,
    utcnow,
)


def dashboard_payload(db, *, include_api_details=True) -> dict:
    """Build everything the dashboard shows with as few queries as possible.

    The flight table is small, so it is loaded once and the status series, the
    recently updated list and the upcoming departures are derived from it.
    """
    now = utcnow()
    flights = db.query(Flight).filter(Flight.archived.is_(False)).all()
    runways = db.query(Runway).order_by(Runway.ident).all()

    counts = Counter(f.status for f in flights)
    runway_counts = Counter(r.status for r in runways)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    scheduled_arrivals = sum(1 for f in flights if f.direction == "arrival" and f.status == "scheduled")
    scheduled_departures = sum(1 for f in flights if f.direction == "departure" and f.status == "scheduled")
    active_flights = sum(1 for f in flights if f.status in ACTIVE_STATUSES)

    # 7-day activity series (departures per day and arrivals per day)
    days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    dep_series, arr_series, day_labels = [], [], []
    for day in days:
        day_end = day + timedelta(days=1)
        dep_series.append(
            sum(
                1
                for f in flights
                if f.direction == "departure" and f.scheduled_departure
                and day <= f.scheduled_departure < day_end
            )
        )
        arr_series.append(
            sum(
                1
                for f in flights
                if f.direction == "arrival" and f.scheduled_arrival
                and day <= f.scheduled_arrival < day_end
            )
        )
        day_labels.append(day.strftime("%a %d"))

    # Hourly movements for today
    hourly = [0] * 24
    for flight in flights:
        stamp = flight.actual_departure or flight.scheduled_departure
        if stamp and stamp.date() == today.date():
            hourly[stamp.hour] += 1

    # The profile count travels with the alert rows, so it costs no extra query.
    profile_count = select(func.count(Profile.id)).scalar_subquery()
    alert_rows = db.query(Alert, profile_count).filter(Alert.status == "open").all()
    open_alerts = [row[0] for row in alert_rows]
    controller_count = alert_rows[0][1] if alert_rows else db.query(func.count(Profile.id)).scalar()
    severity_counts = Counter(a.severity for a in open_alerts)

    runway_map = {r.id: r.ident for r in runways}
    recent_flights = sorted(flights, key=lambda f: f.updated_at, reverse=True)[:7]
    upcoming = sorted(
        (f for f in flights if f.scheduled_departure and f.scheduled_departure >= now),
        key=lambda f: f.scheduled_departure,
    )[:6]
    instructions = (
        db.query(ATCInstruction).order_by(ATCInstruction.created_at.desc()).limit(5).all()
    )
    weather = db.query(WeatherRecord).order_by(WeatherRecord.observed_at.desc()).first()
    latest_alerts = sorted(
        open_alerts,
        key=lambda a: (a.is_read, -a.created_at.timestamp()),
    )[:5]
    recent_activity, active_notams = [], []
    if include_api_details:
        recent_activity = db.query(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(6).all()
        active_notams = (
            db.query(Notam)
            .filter(Notam.is_active.is_(True))
            .order_by(Notam.starts_at.desc())
            .limit(3)
            .all()
        )

    flight_numbers = {f.id: f.flight_no for f in flights}

    return {
        "generated_at": now,
        "stats": {
            "total_flights": len(flights),
            "active_flights": active_flights,
            "scheduled_arrivals": scheduled_arrivals,
            "scheduled_departures": scheduled_departures,
            "landed": counts.get("landed", 0),
            "delayed": counts.get("delayed", 0),
            "cancelled": counts.get("cancelled", 0),
            "available_runways": runway_counts.get("available", 0),
            "occupied_runways": runway_counts.get("occupied", 0),
            "active_alerts": len(open_alerts),
        },
        "charts": {
            "days": day_labels,
            "departures": dep_series,
            "arrivals": arr_series,
            "hourly": hourly,
            "statuses": [
                {"key": key, "label": STATUS_LABELS[key], "count": counts.get(key, 0)}
                for key in STATUS_LABELS
            ],
        },
        "runways": [
            {
                "ident": r.ident,
                "status": r.status,
                "flight_no": flight_numbers.get(r.assigned_flight_id),
            }
            for r in runways
        ],
        "runway_totals": dict(runway_counts),
        "recent_flights": recent_flights,
        "runway_map": runway_map,
        "upcoming": upcoming,
        "instructions": instructions,
        "flight_numbers": flight_numbers,
        "weather": weather,
        "alerts": latest_alerts,
        "alert_severities": {
            "critical": severity_counts.get("critical", 0),
            "warning": severity_counts.get("warning", 0),
            "info": severity_counts.get("info", 0),
        },
        "activity": recent_activity,
        "notams": active_notams,
        "controller_count": controller_count,
    }
