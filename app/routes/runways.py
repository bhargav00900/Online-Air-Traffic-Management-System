"""Runway management with database-backed conflict checks."""

from flask import Blueprint, jsonify, render_template, request

from ..auth import admin_required, current_user, login_required
from ..constants import RUNWAY_STATUSES
from ..db import read_session, session_scope
from ..models import Flight, Runway, RunwayAllocation, utcnow
from ..serializers import serialise_allocation, serialise_runway
from ..services.activity import log_activity
from ..services.runways import allocate, allocation_conflict, release
from ..utils import as_int
from ..validators import RUNWAY_RE

bp = Blueprint("runways", __name__)


@bp.get("/runways")
@login_required
def index():
    with read_session() as db:
        runways = db.query(Runway).order_by(Runway.ident).all()
        flights = (
            db.query(Flight)
            .filter(Flight.archived.is_(False), Flight.status.notin_(["cancelled", "landed", "diverted"]))
            .order_by(Flight.scheduled_departure.asc())
            .limit(120)
            .all()
        )
        flight_numbers = {f.id: f.flight_no for f in flights}
        allocations = (
            db.query(RunwayAllocation)
            .order_by(RunwayAllocation.allocated_at.desc())
            .limit(25)
            .all()
        )
        runway_names = {r.id: r.ident for r in runways}
        missing_ids = {
            row.flight_id for row in allocations if row.flight_id not in flight_numbers
        } | {
            r.assigned_flight_id for r in runways if r.assigned_flight_id and r.assigned_flight_id not in flight_numbers
        }
        if missing_ids:
            for flight in db.query(Flight).filter(Flight.id.in_(missing_ids)).all():
                flight_numbers[flight.id] = flight.flight_no

        history = [serialise_allocation(a, runway_names.get(a.runway_id, "—"),
                                        flight_numbers.get(a.flight_id, "—")) for a in allocations]
        counts = {status: sum(1 for r in runways if r.status == status) for status in RUNWAY_STATUSES}

    return render_template(
        "pages/runways.html",
        runways=runways,
        flights=flights,
        flight_numbers=flight_numbers,
        history=history,
        counts=counts,
    )


@bp.post("/api/runways")
@login_required
def api_create():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    ident = str(payload.get("ident", "")).strip().upper()
    if not RUNWAY_RE.match(ident):
        return jsonify({"ok": False, "error": "Use a runway identifier such as 09L or 27.", "field": "ident"}), 422
    with session_scope() as db:
        if db.query(Runway).filter(Runway.ident == ident).first():
            return jsonify({"ok": False, "error": "That runway already exists.", "field": "ident"}), 409
        runway = Runway(
            ident=ident,
            length_m=as_int(payload.get("length_m"), 3000, 500, 6000),
            width_m=as_int(payload.get("width_m"), 45, 20, 100),
            surface=str(payload.get("surface", "Asphalt"))[:30] or "Asphalt",
            ils_equipped=str(payload.get("ils_equipped", "")).lower() in {"on", "true", "1", "yes"},
            status="available",
            remarks=str(payload.get("remarks", "")).strip()[:400] or None,
        )
        db.add(runway)
        db.flush()
        log_activity(db, user, "runway.create", "runway", runway.id, f"Created runway {runway.ident}.")
        return jsonify({"ok": True, "message": f"Runway {runway.ident} created.", "runway": serialise_runway(runway)})


@bp.patch("/api/runways/<runway_id>")
@login_required
def api_update(runway_id: str):
    payload = request.get_json(silent=True) or {}
    user = current_user()
    with session_scope() as db:
        runway = db.get(Runway, runway_id)
        if not runway:
            return jsonify({"ok": False, "error": "Runway not found."}), 404
        if "ident" in payload:
            ident = str(payload["ident"]).strip().upper()
            if not RUNWAY_RE.match(ident):
                return jsonify({"ok": False, "error": "Use a runway identifier such as 09L or 27.", "field": "ident"}), 422
            clash = db.query(Runway).filter(Runway.ident == ident, Runway.id != runway.id).first()
            if clash:
                return jsonify({"ok": False, "error": "That runway identifier is already used.", "field": "ident"}), 409
            runway.ident = ident
        if "status" in payload:
            status = str(payload["status"])
            if status not in RUNWAY_STATUSES:
                return jsonify({"ok": False, "error": "Unknown runway status.", "field": "status"}), 422
            if status in {"reserved", "maintenance", "closed"} and runway.assigned_flight_id:
                return jsonify(
                    {
                        "ok": False,
                        "error": f"Release runway {runway.ident} before setting it to {status.replace('_', ' ')}.",
                        "field": "status",
                    }
                ), 409
            if status == "available":
                release(db, runway, user, "Runway set to available.")
            runway.status = status
        for field, limits in (("length_m", (500, 6000)), ("width_m", (20, 100))):
            if field in payload:
                setattr(runway, field, as_int(payload[field], getattr(runway, field), *limits))
        if "surface" in payload:
            runway.surface = str(payload["surface"])[:30] or runway.surface
        if "ils_equipped" in payload:
            runway.ils_equipped = str(payload["ils_equipped"]).lower() in {"on", "true", "1", "yes"}
        if "remarks" in payload:
            runway.remarks = str(payload["remarks"]).strip()[:400] or None
        runway.updated_at = utcnow()
        log_activity(db, user, "runway.update", "runway", runway.id,
                     f"Updated runway {runway.ident} (status {runway.status}).")
        return jsonify({"ok": True, "message": f"Runway {runway.ident} updated.", "runway": serialise_runway(runway)})


@bp.post("/api/runways/<runway_id>/allocate")
@login_required
def api_allocate(runway_id: str):
    payload = request.get_json(silent=True) or {}
    flight_id = str(payload.get("flight_id", "")).strip()
    user = current_user()
    with session_scope() as db:
        runway = db.get(Runway, runway_id)
        if not runway:
            return jsonify({"ok": False, "error": "Runway not found."}), 404
        flight = db.get(Flight, flight_id)
        if not flight:
            return jsonify({"ok": False, "error": "Select a flight to allocate.", "field": "flight_id"}), 422
        conflict = allocation_conflict(db, runway.id, flight.id)
        if conflict:
            log_activity(db, user, "runway.conflict", "runway", runway.id,
                         f"Allocation rejected for {flight.flight_no} on {runway.ident}: {conflict}")
            return jsonify({"ok": False, "error": conflict, "conflict": True}), 409
        problem = allocate(db, runway, flight, user)
        if problem:
            return jsonify({"ok": False, "error": problem, "conflict": True}), 409
        log_activity(db, user, "runway.allocate", "runway", runway.id,
                     f"Runway {runway.ident} allocated to {flight.flight_no}.")
        return jsonify({"ok": True, "message": f"Runway {runway.ident} allocated to {flight.flight_no}."})


@bp.post("/api/runways/<runway_id>/release")
@login_required
def api_release(runway_id: str):
    user = current_user()
    with session_scope() as db:
        runway = db.get(Runway, runway_id)
        if not runway:
            return jsonify({"ok": False, "error": "Runway not found."}), 404
        flight_no = "—"
        if runway.assigned_flight_id:
            flight = db.get(Flight, runway.assigned_flight_id)
            flight_no = flight.flight_no if flight else "—"
        release(db, runway, user)
        log_activity(db, user, "runway.release", "runway", runway.id,
                     f"Runway {runway.ident} released (was {flight_no}).")
        return jsonify({"ok": True, "message": f"Runway {runway.ident} released and available."})


@bp.get("/api/runways/<runway_id>/allocations")
@login_required
def api_history(runway_id: str):
    with read_session() as db:
        runway = db.get(Runway, runway_id)
        if not runway:
            return jsonify({"ok": False, "error": "Runway not found."}), 404
        rows = (
            db.query(RunwayAllocation)
            .filter(RunwayAllocation.runway_id == runway.id)
            .order_by(RunwayAllocation.allocated_at.desc())
            .all()
        )
        flight_ids = {row.flight_id for row in rows}
        numbers = (
            {f.id: f.flight_no for f in db.query(Flight).filter(Flight.id.in_(flight_ids)).all()}
            if flight_ids
            else {}
        )
        return jsonify(
            {
                "ok": True,
                "runway": runway.ident,
                "allocations": [
                    serialise_allocation(row, runway.ident, numbers.get(row.flight_id, "—"))
                    for row in rows
                ],
            }
        )


@bp.delete("/api/runways/<runway_id>")
@admin_required
def api_delete(runway_id: str):
    user = current_user()
    with session_scope() as db:
        runway = db.get(Runway, runway_id)
        if not runway:
            return jsonify({"ok": False, "error": "Runway not found."}), 404
        if runway.assigned_flight_id:
            return jsonify({"ok": False, "error": "Release the runway before deleting it."}), 409
        ident = runway.ident
        for allocation in db.query(RunwayAllocation).filter(RunwayAllocation.runway_id == runway.id).all():
            db.delete(allocation)
        db.delete(runway)
        log_activity(db, user, "runway.delete", "runway", runway_id, f"Deleted runway {ident}.")
        return jsonify({"ok": True, "message": f"Runway {ident} deleted."})
