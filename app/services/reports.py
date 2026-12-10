"""Report queries shared by the preview, PDF and CSV exports."""

from collections import Counter
from datetime import timedelta

from sqlalchemy import or_

from ..constants import FLIGHT_STATUSES, STATUS_LABELS
from ..models import Flight, Runway, utcnow
from ..utils import parse_dt


PRESETS = {
    "all": "All flight records",
    "daily": "Daily airport activity",
    "arrivals": "Arrival operations",
    "departures": "Departure operations",
    "single": "Single flight report",
    "custom": "Custom filtered report",
}


def build_report(db, args) -> dict:
    preset = (args.get("preset") or "all").lower()
    if preset not in PRESETS:
        preset = "all"

    query = db.query(Flight)
    filters: list[tuple[str, str]] = []

    if preset == "arrivals":
        query = query.filter(Flight.direction == "arrival")
        filters.append(("Operation", "Arrivals only"))
    elif preset == "departures":
        query = query.filter(Flight.direction == "departure")
        filters.append(("Operation", "Departures only"))
    elif preset == "daily":
        start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        query = query.filter(
            or_(
                Flight.scheduled_departure >= start,
                Flight.scheduled_arrival >= start,
                Flight.scheduled_departure.is_(None),
            )
        )
        filters.append(("Window", "Today (UTC) from " + start.strftime("%d %b %Y %H:%M")))
    elif preset == "single":
        flight_no = (args.get("flight_no") or "").strip().upper()
        if flight_no:
            query = query.filter(Flight.flight_no == flight_no)
            filters.append(("Flight number", flight_no))

    airline = (args.get("airline") or "").strip()
    if airline:
        query = query.filter(Flight.airline.ilike(f"%{airline}%"))
        filters.append(("Airline", airline))

    status = (args.get("status") or "").strip()
    if status in FLIGHT_STATUSES:
        query = query.filter(Flight.status == status)
        filters.append(("Status", STATUS_LABELS[status]))

    runway_ident = (args.get("runway") or "").strip().upper()
    if runway_ident:
        runway = db.query(Runway).filter(Runway.ident == runway_ident).first()
        if runway:
            query = query.filter(Flight.runway_id == runway.id)
            filters.append(("Runway", runway.ident))

    try:
        date_from = parse_dt(args.get("date_from"), "start date")
        date_to = parse_dt(args.get("date_to"), "end date")
    except ValueError:
        date_from, date_to = None, None
    if date_from:
        query = query.filter(
            or_(Flight.scheduled_departure >= date_from, Flight.scheduled_arrival >= date_from)
        )
        filters.append(("From", date_from.strftime("%d %b %Y %H:%M")))
    if date_to:
        query = query.filter(
            or_(Flight.scheduled_departure <= date_to, Flight.scheduled_arrival <= date_to)
        )
        filters.append(("To", date_to.strftime("%d %b %Y %H:%M")))

    include_archived = str(args.get("archived", "")).lower() in {"1", "on", "true"}
    if not include_archived:
        query = query.filter(Flight.archived.is_(False))
    else:
        filters.append(("Include archived", "Yes"))

    flights = query.order_by(Flight.scheduled_departure.asc().nullslast()).limit(1000).all()

    runways = {r.id: r.ident for r in db.query(Runway).all()}
    status_counts = Counter(f.status for f in flights)
    airlines = sorted({f.airline for f in flights})

    summary = {
        "total": len(flights),
        "arrivals": sum(1 for f in flights if f.direction == "arrival"),
        "departures": sum(1 for f in flights if f.direction == "departure"),
        "landed": status_counts.get("landed", 0),
        "delayed": status_counts.get("delayed", 0),
        "cancelled": status_counts.get("cancelled", 0),
        "active": sum(1 for f in flights if f.status in {"boarding", "taxiing", "departed", "in_air", "approaching", "landing"}),
        "airlines": len(airlines),
        "with_runway": sum(1 for f in flights if f.runway_id),
    }

    title = PRESETS[preset]
    if preset == "single" and (args.get("flight_no") or "").strip():
        title = f"Flight report {args['flight_no'].strip().upper()}"

    if not filters:
        filters.append(("Scope", "All records in the database"))

    return {
        "preset": preset,
        "title": title,
        "flights": flights,
        "runways": runways,
        "filters": filters,
        "summary": summary,
        "status_counts": [
            {"key": key, "label": STATUS_LABELS[key], "count": status_counts.get(key, 0)}
            for key in FLIGHT_STATUSES
        ],
        "airlines": airlines,
        "generated_at": utcnow(),
    }
