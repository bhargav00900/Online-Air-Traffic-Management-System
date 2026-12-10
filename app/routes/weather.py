"""Weather observations and simulated NOTAM advisories."""

from flask import Blueprint, jsonify, render_template, request

from ..auth import admin_required, current_user, login_required
from ..db import read_session, session_scope
from ..models import Notam, Profile, WeatherRecord, utcnow
from ..serializers import serialise_notam, serialise_weather
from ..services.activity import log_activity
from ..utils import as_float, as_int, parse_dt

bp = Blueprint("weather", __name__)

SEVERITIES = ("info", "warning", "critical")


@bp.get("/weather")
@login_required
def index():
    with read_session() as db:
        observations = (
            db.query(WeatherRecord).order_by(WeatherRecord.observed_at.desc()).limit(8).all()
        )
        latest = observations[0] if observations else None
        notams = db.query(Notam).order_by(Notam.is_active.desc(), Notam.starts_at.desc()).limit(20).all()
        creators = {}
        for notam in notams:
            if notam.created_by and notam.created_by not in creators:
                profile = db.get(Profile, notam.created_by)
                creators[notam.created_by] = profile.full_name if profile else None
        notam_rows = [
            {
                "id": n.id,
                "reference": n.reference,
                "category": n.category,
                "severity": n.severity,
                "body": n.body,
                "starts_at": n.starts_at,
                "ends_at": n.ends_at,
                "is_active": n.is_active,
                "created_by_name": creators.get(n.created_by),
            }
            for n in notams
        ]
        active_count = sum(1 for n in notams if n.is_active)
    return render_template(
        "pages/weather.html",
        observations=observations,
        latest=latest,
        notams=notam_rows,
        active_notams=active_count,
        severities=SEVERITIES,
    )


@bp.post("/api/weather")
@login_required
def api_create_weather():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    try:
        observed_at = parse_dt(payload.get("observed_at")) or utcnow()
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc), "field": "observed_at"}), 422
    with session_scope() as db:
        record = WeatherRecord(
            airport_code=str(payload.get("airport_code", "PBLX")).strip().upper()[:8] or "PBLX",
            temperature_c=as_float(payload.get("temperature_c"), 24.0, -60, 60),
            wind_speed_kt=as_int(payload.get("wind_speed_kt"), 8, 0, 200),
            wind_direction=as_int(payload.get("wind_direction"), 270, 0, 360),
            visibility_km=as_float(payload.get("visibility_km"), 10.0, 0, 100),
            humidity_pct=as_int(payload.get("humidity_pct"), 55, 0, 100),
            pressure_hpa=as_int(payload.get("pressure_hpa"), 1013, 850, 1100),
            conditions=str(payload.get("conditions", "Clear")).strip()[:60] or "Clear",
            advisory=str(payload.get("advisory", "")).strip()[:500] or None,
            source="simulated",
            observed_at=observed_at,
            recorded_by=user.id if user else None,
        )
        db.add(record)
        db.flush()
        log_activity(db, user, "weather.observe", "weather", record.id,
                     f"Recorded observation: {record.conditions}, {record.temperature_c}C.")
        return jsonify({"ok": True, "message": "Simulated weather observation recorded."})


@bp.patch("/api/weather/<record_id>")
@login_required
def api_update_weather(record_id: str):
    payload = request.get_json(silent=True) or {}
    user = current_user()
    with session_scope() as db:
        record = db.get(WeatherRecord, record_id)
        if not record:
            return jsonify({"ok": False, "error": "Observation not found."}), 404
        if "temperature_c" in payload:
            record.temperature_c = as_float(payload["temperature_c"], record.temperature_c, -60, 60)
        if "wind_speed_kt" in payload:
            record.wind_speed_kt = as_int(payload["wind_speed_kt"], record.wind_speed_kt, 0, 200)
        if "wind_direction" in payload:
            record.wind_direction = as_int(payload["wind_direction"], record.wind_direction, 0, 360)
        if "visibility_km" in payload:
            record.visibility_km = as_float(payload["visibility_km"], record.visibility_km, 0, 100)
        if "humidity_pct" in payload:
            record.humidity_pct = as_int(payload["humidity_pct"], record.humidity_pct, 0, 100)
        if "pressure_hpa" in payload:
            record.pressure_hpa = as_int(payload["pressure_hpa"], record.pressure_hpa, 850, 1100)
        if "conditions" in payload:
            record.conditions = str(payload["conditions"]).strip()[:60] or record.conditions
        if "advisory" in payload:
            record.advisory = str(payload["advisory"]).strip()[:500] or None
        log_activity(db, user, "weather.update", "weather", record.id, "Observation updated.")
        return jsonify({"ok": True, "message": "Observation updated."})


@bp.post("/api/notams")
@login_required
def api_create_notam():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    reference = str(payload.get("reference", "")).strip().upper()[:24]
    body = str(payload.get("body", "")).strip()[:800]
    severity = str(payload.get("severity", "info"))
    if len(reference) < 4:
        return jsonify({"ok": False, "error": "Enter an advisory reference, for example PBLX-A-0005.", "field": "reference"}), 422
    if len(body) < 8:
        return jsonify({"ok": False, "error": "Write the advisory text.", "field": "body"}), 422
    if severity not in SEVERITIES:
        return jsonify({"ok": False, "error": "Select a valid severity.", "field": "severity"}), 422
    try:
        starts_at = parse_dt(payload.get("starts_at")) or utcnow()
        ends_at = parse_dt(payload.get("ends_at"))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc), "field": "starts_at"}), 422

    with session_scope() as db:
        if db.query(Notam).filter(Notam.reference == reference).first():
            return jsonify({"ok": False, "error": "That reference already exists.", "field": "reference"}), 409
        notam = Notam(
            airport_code=str(payload.get("airport_code", "PBLX")).strip().upper()[:8] or "PBLX",
            reference=reference,
            category=str(payload.get("category", "general")).strip()[:40] or "general",
            severity=severity,
            body=body,
            starts_at=starts_at,
            ends_at=ends_at,
            is_active=True,
            created_by=user.id if user else None,
        )
        db.add(notam)
        db.flush()
        log_activity(db, user, "notam.create", "notam", notam.id, f"Simulated advisory {reference} published.")
        return jsonify({"ok": True, "message": f"Simulated advisory {reference} created."})


@bp.patch("/api/notams/<notam_id>")
@login_required
def api_update_notam(notam_id: str):
    payload = request.get_json(silent=True) or {}
    user = current_user()
    with session_scope() as db:
        notam = db.get(Notam, notam_id)
        if not notam:
            return jsonify({"ok": False, "error": "Advisory not found."}), 404
        if "is_active" in payload:
            notam.is_active = bool(payload["is_active"])
        if "severity" in payload and payload["severity"] in SEVERITIES:
            notam.severity = payload["severity"]
        if "body" in payload:
            body = str(payload["body"]).strip()[:800]
            if len(body) < 8:
                return jsonify({"ok": False, "error": "Write the advisory text.", "field": "body"}), 422
            notam.body = body
        if "category" in payload:
            notam.category = str(payload["category"])[:40] or notam.category
        try:
            if "ends_at" in payload:
                notam.ends_at = parse_dt(payload["ends_at"])
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc), "field": "ends_at"}), 422
        notam.updated_at = utcnow()
        log_activity(db, user, "notam.update", "notam", notam.id,
                     f"Advisory {notam.reference} {'activated' if notam.is_active else 'deactivated'}.")
        return jsonify({"ok": True, "message": f"Advisory {notam.reference} updated."})


@bp.delete("/api/notams/<notam_id>")
@admin_required
def api_delete_notam(notam_id: str):
    user = current_user()
    with session_scope() as db:
        notam = db.get(Notam, notam_id)
        if not notam:
            return jsonify({"ok": False, "error": "Advisory not found."}), 404
        reference = notam.reference
        db.delete(notam)
        log_activity(db, user, "notam.delete", "notam", notam_id, f"Advisory {reference} deleted.")
        return jsonify({"ok": True, "message": f"Advisory {reference} deleted."})


@bp.get("/api/weather/latest")
@login_required
def api_latest():
    with read_session() as db:
        record = db.query(WeatherRecord).order_by(WeatherRecord.observed_at.desc()).first()
        if not record:
            return jsonify({"ok": True, "weather": None})
        return jsonify({"ok": True, "weather": serialise_weather(record)})
