"""Simulated air traffic radar."""

import hashlib

from flask import Blueprint, jsonify, render_template

from ..auth import login_required
from ..db import session_scope
from ..models import Flight, Runway, utcnow
from ..utils import iso

bp = Blueprint("radar", __name__)

TERMINAL = {"landed", "cancelled", "diverted"}


def _seed(flight_no: str) -> int:
    return int(hashlib.sha256(flight_no.encode("utf-8")).hexdigest()[:8], 16)


def track_for(flight: Flight) -> dict:
    """Deterministic simulated position derived from the flight record."""
    seed = _seed(flight.flight_no)
    bearing = seed % 360
    range_nm = 6 + (seed >> 8) % 26
    if flight.status == "approaching":
        range_nm = 4 + (seed >> 12) % 10
    elif flight.status == "landing":
        range_nm = 2 + (seed >> 12) % 5
    elif flight.status in {"departed", "in_air"}:
        range_nm = 12 + (seed >> 8) % 22
    heading = (bearing + 180) % 360 if flight.direction == "arrival" else bearing
    return {
        "id": flight.id,
        "flight_no": flight.flight_no,
        "airline": flight.airline,
        "aircraft_type": flight.aircraft_type,
        "origin": flight.origin,
        "destination": flight.destination,
        "direction": flight.direction,
        "status": flight.status,
        "altitude_ft": flight.altitude_ft or (9000 if flight.direction == "arrival" else 4000),
        "speed_kts": flight.speed_kts or (240 if flight.direction == "arrival" else 210),
        "bearing": bearing,
        "range_nm": range_nm,
        "heading": heading,
        "gate": flight.gate,
    }


@bp.get("/radar")
@login_required
def index():
    with session_scope() as db:
        runways = db.query(Runway).order_by(Runway.ident).all()
        runway_rows = [
            {"ident": r.ident, "status": r.status, "heading": int("".join(c for c in r.ident if c.isdigit()) or 0) * 10 % 360}
            for r in runways
        ]
    return render_template("pages/radar.html", runways=runway_rows)


@bp.get("/api/radar/tracks")
@login_required
def api_tracks():
    with session_scope() as db:
        flights = (
            db.query(Flight)
            .filter(Flight.archived.is_(False), Flight.status.notin_(list(TERMINAL)))
            .order_by(Flight.scheduled_departure.asc())
            .limit(40)
            .all()
        )
        tracks = [track_for(f) for f in flights]
    return jsonify(
        {
            "ok": True,
            "mode": "simulation",
            "generated_at": iso(utcnow()),
            "tracks": tracks,
            "disclaimer": "Simulated tracks generated from flight records. No live surveillance data.",
        }
    )
