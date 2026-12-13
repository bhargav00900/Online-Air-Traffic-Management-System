"""Dashboard page and live statistics API."""

from flask import Blueprint, jsonify, render_template

from ..auth import current_user, login_required
from ..db import read_session
from ..serializers import serialise_alert, serialise_flight, serialise_instruction, serialise_weather
from ..services.monitor import run_scan
from ..services.stats import dashboard_payload
from ..utils import iso

bp = Blueprint("dashboard", __name__)


def _json_payload(db) -> dict:
    data = dashboard_payload(db)
    runway_map = data.pop("runway_map", {})
    flight_numbers = data.pop("flight_numbers", {})
    return {
        "ok": True,
        "generated_at": iso(data["generated_at"]),
        "stats": data["stats"],
        "charts": data["charts"],
        "runways": data["runways"],
        "runway_totals": data["runway_totals"],
        "alert_severities": data["alert_severities"],
        "weather": serialise_weather(data["weather"]) if data["weather"] else None,
        "recent_flights": [serialise_flight(f, runway_map) for f in data["recent_flights"]],
        "upcoming": [serialise_flight(f, runway_map) for f in data["upcoming"]],
        "alerts": [serialise_alert(a, flight_numbers.get(a.flight_id)) for a in data["alerts"]],
        "instructions": [serialise_instruction(i, flight_numbers.get(i.flight_id)) for i in data["instructions"]],
        "activity": [
            {
                "actor_name": a.actor_name,
                "action": a.action,
                "entity_type": a.entity_type,
                "details": a.details,
                "created_at": iso(a.created_at),
            }
            for a in data["activity"]
        ],
        "notams": [{"reference": n.reference, "severity": n.severity, "body": n.body} for n in data["notams"]],
        "controller_count": data["controller_count"],
    }


@bp.get("/dashboard")
@login_required
def index():
    try:
        run_scan()
    except Exception:  # noqa: BLE001 - monitoring must not block the page
        pass
    # One payload for both the template and the chart data. Building it twice
    # used to double every query on the slowest page.
    with read_session() as db:
        view = dashboard_payload(db, include_api_details=False)
    return render_template(
        "pages/dashboard.html",
        data=view,
        view=view,
        user=current_user(),
    )


@bp.get("/api/dashboard")
@login_required
def api_dashboard():
    with read_session() as db:
        return jsonify(_json_payload(db))


@bp.post("/api/dashboard/scan")
@login_required
def api_scan():
    result = run_scan(force=True)
    return jsonify(
        {
            "ok": True,
            "message": f"Monitoring scan complete. {result['created']} new alert(s), {result['resolved']} resolved.",
            "result": result,
        }
    )
