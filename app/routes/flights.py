"""Flight management, arrivals and departures."""

from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import case, func

from ..auth import admin_required, current_user, login_required
from ..constants import ALLOWED_TRANSITIONS, ACTIVE_STATUSES, FLIGHT_STATUSES, STATUS_LABELS
from ..db import read_session, session_scope
from ..models import Airport, Flight, Runway, utcnow
from ..serializers import serialise_flight
from ..services.activity import log_activity
from ..services.runways import BLOCKING_STATUSES, allocate, allocation_conflict, release
from ..utils import as_int, parse_dt, to_local_input
from ..validators import validate_flight_no

bp = Blueprint("flights", __name__)
PAGE_SIZE = 12

SORTS = {
    "departure": (Flight.scheduled_departure.asc(),),
    "departure_desc": (Flight.scheduled_departure.desc(),),
    "arrival": (Flight.scheduled_arrival.asc(),),
    "arrival_desc": (Flight.scheduled_arrival.desc(),),
    "flight_no": (Flight.flight_no.asc(),),
    "airline": (Flight.airline.asc(),),
    "status": (Flight.status.asc(),),
    "updated": (Flight.updated_at.desc(),),
}


def _filtered(db, args, direction: str | None = None):
    query = db.query(Flight)
    if args.get("archived") != "1":
        query = query.filter(Flight.archived.is_(False))
    search = (args.get("q") or "").strip()
    if search:
        like = f"%{search}%"
        query = query.filter(
            Flight.flight_no.ilike(like)
            | Flight.airline.ilike(like)
            | Flight.origin.ilike(like)
            | Flight.destination.ilike(like)
            | Flight.gate.ilike(like)
        )
    status = args.get("status")
    if status in FLIGHT_STATUSES:
        query = query.filter(Flight.status == status)
    if direction:
        query = query.filter(Flight.direction == direction)
    elif args.get("direction") in {"arrival", "departure"}:
        query = query.filter(Flight.direction == args["direction"])
    sort = args.get("sort", "departure")
    return query.order_by(*SORTS.get(sort, SORTS["departure"]))


def _summary_counts(db) -> dict:
    """Total, active, delayed and cancelled flights in one query."""
    summary = db.query(
        func.count(Flight.id),
        func.count(case((Flight.status.in_(ACTIVE_STATUSES), 1))),
        func.count(case((Flight.status == "delayed", 1))),
        func.count(case((Flight.status == "cancelled", 1))),
    ).filter(Flight.archived.is_(False)).one()
    return {"total": summary[0], "active": summary[1], "delayed": summary[2], "cancelled": summary[3]}


def _page_data(db, args, direction: str | None = None) -> dict:
    query = _filtered(db, args, direction)
    total = query.count()
    page = max(1, as_int(args.get("page"), 1))
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    flights = query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all()
    runways = db.query(Runway).order_by(Runway.ident).all()
    airports = db.query(Airport).order_by(Airport.icao).all()
    return {
        "flights": flights,
        "forms": dict({f.id: flight_form_payload(f) for f in flights}, new=flight_form_payload(None)),
        "total": total,
        "page": page,
        "pages": pages,
        "page_size": PAGE_SIZE,
        "runways": runways,
        "airports": airports,
        "runway_map": {r.id: r.ident for r in runways},
        "filters": {
            "q": args.get("q", ""),
            "status": args.get("status", ""),
            "direction": args.get("direction", ""),
            "sort": args.get("sort", "departure"),
            "archived": args.get("archived", ""),
        },
        "counts": _summary_counts(db),
    }


@bp.get("/flights")
@login_required
def index():
    with read_session() as db:
        data = _page_data(db, request.args)
    return render_template("pages/flights.html", **data, mode="all")


@bp.get("/arrivals")
@login_required
def arrivals():
    with read_session() as db:
        data = _page_data(db, request.args, direction="arrival")
        arrivals_today = (
            db.query(Flight)
            .filter(Flight.direction == "arrival", Flight.archived.is_(False))
            .order_by(Flight.scheduled_arrival.asc())
            .limit(200)
            .all()
        )
        data["today_board"] = arrivals_today[:8]
    return render_template("pages/operations.html", **data, mode="arrival",
                           title="Arrivals", subtitle="Inbound traffic, sequencing and landing progress.")


@bp.get("/departures")
@login_required
def departures():
    with read_session() as db:
        data = _page_data(db, request.args, direction="departure")
        board = (
            db.query(Flight)
            .filter(Flight.direction == "departure", Flight.archived.is_(False))
            .order_by(Flight.scheduled_departure.asc())
            .limit(8)
            .all()
        )
        data["today_board"] = board
    return render_template("pages/operations.html", **data, mode="departure",
                           title="Departures", subtitle="Outbound traffic, boarding and runway slots.")


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def _clean_payload(db, payload: dict, existing: Flight | None = None):
    errors: dict[str, str] = {}
    data: dict = {}

    flight_no = str(payload.get("flight_no", "")).strip().upper()
    problem = validate_flight_no(flight_no)
    if problem:
        errors["flight_no"] = problem
    else:
        clash = db.query(Flight).filter(Flight.flight_no == flight_no, Flight.id != (existing.id if existing else "")).first()
        if clash:
            errors["flight_no"] = f"Flight number {flight_no} already exists."
    data["flight_no"] = flight_no

    airline = str(payload.get("airline", "")).strip()[:80]
    if not airline:
        errors["airline"] = "Airline name is required."
    data["airline"] = airline

    aircraft = str(payload.get("aircraft_type", "")).strip()[:40] or "A320"
    data["aircraft_type"] = aircraft

    origin = str(payload.get("origin", "")).strip().upper()[:8]
    destination = str(payload.get("destination", "")).strip().upper()[:8]
    if not 2 <= len(origin) <= 8:
        errors["origin"] = "Enter a valid origin airport code."
    if not 2 <= len(destination) <= 8:
        errors["destination"] = "Enter a valid destination airport code."
    if origin and origin == destination:
        errors["destination"] = "Origin and destination must be different."
    data["origin"] = origin
    data["destination"] = destination

    direction = payload.get("direction", "departure")
    data["direction"] = direction if direction in {"arrival", "departure"} else "departure"

    for field_name in ("scheduled_departure", "scheduled_arrival", "actual_departure", "actual_arrival"):
        try:
            data[field_name] = parse_dt(payload.get(field_name), field_name)
        except ValueError as exc:
            errors[field_name] = str(exc)

    dep = data.get("scheduled_departure")
    arr = data.get("scheduled_arrival")
    if data.get("actual_departure") and dep and data["actual_departure"] < dep:
        errors["actual_departure"] = "Actual departure cannot be before the scheduled departure."
    if data.get("actual_arrival") and arr and data["actual_arrival"] < arr:
        errors["actual_arrival"] = "Actual arrival cannot be before the scheduled arrival."
    if dep and arr and arr < dep and data["direction"] == "arrival":
        errors["scheduled_arrival"] = "Arrival time must be after the departure time."
    if not dep and not arr:
        errors["scheduled_departure"] = "Enter a scheduled departure or arrival time."

    status = payload.get("status", "scheduled")
    if status not in FLIGHT_STATUSES:
        errors["status"] = "Select a valid flight status."
    elif existing and status != existing.status and status not in ALLOWED_TRANSITIONS.get(existing.status, set()):
        allowed = ", ".join(STATUS_LABELS[s] for s in sorted(ALLOWED_TRANSITIONS.get(existing.status, set())) or ["none"])
        errors["status"] = f"Invalid change from {STATUS_LABELS[existing.status]} to {STATUS_LABELS[status]}. Allowed: {allowed}."
    data["status"] = status

    runway_id = payload.get("runway_id") or None
    if runway_id:
        runway = db.get(Runway, runway_id)
        if not runway:
            errors["runway_id"] = "Select a valid runway."
        else:
            conflict = allocation_conflict(
                db,
                runway_id,
                existing.id if existing else None,
                flight_time=data.get("scheduled_departure") or data.get("scheduled_arrival"),
                flight_status=data.get("status"),
            )
            if conflict and runway.assigned_flight_id != (existing.id if existing else None):
                errors["runway_id"] = conflict
        data["runway_id"] = runway_id
    else:
        data["runway_id"] = None

    gate = str(payload.get("gate", "")).strip()[:10]
    data["gate"] = gate or None
    data["altitude_ft"] = as_int(payload.get("altitude_ft"), 0, 0, 60000)
    data["speed_kts"] = as_int(payload.get("speed_kts"), 0, 0, 900)
    remarks = str(payload.get("remarks", "")).strip()[:600]
    data["remarks"] = remarks or None

    return data, errors


def flight_form_payload(flight: Flight | None) -> dict:
    if not flight:
        return {
            "flight_no": "", "airline": "", "aircraft_type": "A320",
            "origin": "PBLX", "destination": "", "direction": "departure",
            "scheduled_departure": "", "scheduled_arrival": "",
            "actual_departure": "", "actual_arrival": "",
            "runway_id": "", "gate": "", "altitude_ft": 0, "speed_kts": 0,
            "status": "scheduled", "remarks": "",
        }
    return {
        "flight_no": flight.flight_no,
        "airline": flight.airline,
        "aircraft_type": flight.aircraft_type,
        "origin": flight.origin,
        "destination": flight.destination,
        "direction": flight.direction,
        "scheduled_departure": to_local_input(flight.scheduled_departure),
        "scheduled_arrival": to_local_input(flight.scheduled_arrival),
        "actual_departure": to_local_input(flight.actual_departure),
        "actual_arrival": to_local_input(flight.actual_arrival),
        "runway_id": flight.runway_id or "",
        "gate": flight.gate or "",
        "altitude_ft": flight.altitude_ft,
        "speed_kts": flight.speed_kts,
        "status": flight.status,
        "remarks": flight.remarks or "",
    }


@bp.get("/api/flights/<flight_id>")
@login_required
def api_get(flight_id: str):
    with read_session() as db:
        flight = db.get(Flight, flight_id)
        if not flight:
            return jsonify({"ok": False, "error": "Flight not found."}), 404
        runway = db.get(Runway, flight.runway_id) if flight.runway_id else None
        return jsonify(
            {
                "ok": True,
                "flight": serialise_flight(flight, {runway.id: runway.ident} if runway else {}),
                "form": flight_form_payload(flight),
                "allowed_statuses": [flight.status] + sorted(ALLOWED_TRANSITIONS.get(flight.status, set())),
            }
        )


@bp.post("/api/flights")
@login_required
def api_create():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    with session_scope() as db:
        data, errors = _clean_payload(db, payload)
        if errors:
            field, message = next(iter(errors.items()))
            return jsonify({"ok": False, "error": message, "field": field, "errors": errors}), 422
        runway_id = data.pop("runway_id", None)
        flight = Flight(**data, created_by=user.id if user else None)
        db.add(flight)
        db.flush()
        runway_map = {}
        if runway_id:
            runway = db.get(Runway, runway_id)
            if not runway:
                db.rollback()
                return jsonify({"ok": False, "error": "Select a valid runway.", "field": "runway_id"}), 422
            problem = allocate(db, runway, flight, user)
            if problem:
                db.rollback()
                return jsonify({"ok": False, "error": problem, "field": "runway_id", "conflict": True}), 409
            runway_map[runway.id] = runway.ident
        log_activity(db, user, "flight.create", "flight", flight.id,
                     f"Created flight {flight.flight_no} ({flight.origin} to {flight.destination}).")
        return jsonify({
            "ok": True,
            "message": f"Flight {flight.flight_no} created.",
            "flight": serialise_flight(flight, runway_map),
        })


@bp.patch("/api/flights/<flight_id>")
@login_required
def api_update(flight_id: str):
    payload = request.get_json(silent=True) or {}
    user = current_user()
    with session_scope() as db:
        flight = db.get(Flight, flight_id)
        if not flight:
            return jsonify({"ok": False, "error": "Flight not found."}), 404
        data, errors = _clean_payload(db, payload, existing=flight)
        if errors:
            field, message = next(iter(errors.items()))
            return jsonify({"ok": False, "error": message, "field": field, "errors": errors}), 422
        previous_runway_id = flight.runway_id
        target_runway_id = data.pop("runway_id", None)
        if data["status"] in BLOCKING_STATUSES:
            target_runway_id = None
        changes = []
        for key, value in data.items():
            if getattr(flight, key) != value:
                changes.append(key)
            setattr(flight, key, value)
        if target_runway_id != previous_runway_id:
            changes.append("runway_id")
        if previous_runway_id and previous_runway_id != target_runway_id:
            old_runway = db.get(Runway, previous_runway_id)
            if old_runway and old_runway.assigned_flight_id == flight.id:
                release(db, old_runway, user, f"Runway unassigned for {flight.flight_no}.")
            flight.runway_id = None
        runway_map = {}
        if target_runway_id:
            new_runway = db.get(Runway, target_runway_id)
            if not new_runway:
                db.rollback()
                return jsonify({"ok": False, "error": "Select a valid runway.", "field": "runway_id"}), 422
            if new_runway.assigned_flight_id != flight.id or flight.runway_id != target_runway_id:
                problem = allocate(db, new_runway, flight, user)
                if problem:
                    db.rollback()
                    return jsonify({"ok": False, "error": problem, "field": "runway_id", "conflict": True}), 409
            runway_map[new_runway.id] = new_runway.ident
        flight.updated_at = utcnow()
        log_activity(db, user, "flight.update", "flight", flight.id,
                     f"Updated {flight.flight_no}: {', '.join(changes) or 'no field changed'}.")
        return jsonify({
            "ok": True,
            "message": f"Flight {flight.flight_no} updated.",
            "flight": serialise_flight(flight, runway_map),
        })


@bp.patch("/api/flights/<flight_id>/status")
@login_required
def api_status(flight_id: str):
    payload = request.get_json(silent=True) or {}
    new_status = str(payload.get("status", ""))
    user = current_user()
    with session_scope() as db:
        flight = db.get(Flight, flight_id)
        if not flight:
            return jsonify({"ok": False, "error": "Flight not found."}), 404
        if new_status not in FLIGHT_STATUSES:
            return jsonify({"ok": False, "error": "Select a valid flight status."}), 422
        if new_status != flight.status and new_status not in ALLOWED_TRANSITIONS.get(flight.status, set()):
            allowed = ", ".join(STATUS_LABELS[s] for s in sorted(ALLOWED_TRANSITIONS.get(flight.status, set())))
            return jsonify(
                {
                    "ok": False,
                    "error": f"Simulated rule: {STATUS_LABELS[flight.status]} cannot move to "
                             f"{STATUS_LABELS[new_status]}. Allowed: {allowed}.",
                }
            ), 422
        previous = flight.status
        flight.status = new_status
        flight.updated_at = utcnow()
        if new_status == "departed" and not flight.actual_departure:
            flight.actual_departure = utcnow()
        if new_status == "landed" and not flight.actual_arrival:
            flight.actual_arrival = utcnow()
        if new_status in BLOCKING_STATUSES and flight.runway_id:
            runway = db.get(Runway, flight.runway_id)
            if runway and runway.assigned_flight_id == flight.id:
                release(db, runway, user, f"Flight {STATUS_LABELS[new_status].lower()}.")
            else:
                flight.runway_id = None
        log_activity(db, user, "flight.status", "flight", flight.id,
                     f"{flight.flight_no} moved from {STATUS_LABELS[previous]} to {STATUS_LABELS[new_status]}.")
        return jsonify(
            {
                "ok": True,
                "message": f"{flight.flight_no} is now {STATUS_LABELS[new_status]}.",
                "status": new_status,
            }
        )


@bp.post("/api/flights/<flight_id>/archive")
@login_required
def api_archive(flight_id: str):
    user = current_user()
    with session_scope() as db:
        flight = db.get(Flight, flight_id)
        if not flight:
            return jsonify({"ok": False, "error": "Flight not found."}), 404
        flight.archived = True
        flight.updated_at = utcnow()
        if flight.runway_id:
            runway = db.get(Runway, flight.runway_id)
            if runway and runway.assigned_flight_id == flight.id:
                from ..services.runways import release

                release(db, runway, user, "Flight archived.")
        log_activity(db, user, "flight.archive", "flight", flight.id, f"Archived flight {flight.flight_no}.")
        return jsonify({"ok": True, "message": f"Flight {flight.flight_no} archived."})


@bp.delete("/api/flights/<flight_id>")
@admin_required
def api_delete(flight_id: str):
    user = current_user()
    with session_scope() as db:
        flight = db.get(Flight, flight_id)
        if not flight:
            return jsonify({"ok": False, "error": "Flight not found."}), 404
        if flight.runway_id:
            runway = db.get(Runway, flight.runway_id)
            if runway and runway.assigned_flight_id == flight.id:
                from ..services.runways import release

                release(db, runway, user, "Flight deleted.")
        flight_no = flight.flight_no
        db.delete(flight)
        log_activity(db, user, "flight.delete", "flight", flight_id, f"Deleted flight {flight_no}.")
        return jsonify({"ok": True, "message": f"Flight {flight_no} deleted."})
