"""Centralised alert and conflict monitoring."""

from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import case, func

from ..auth import current_user, login_required
from ..config import VERCEL_RUNTIME
from ..constants import SEVERITY_ORDER
from ..db import read_session, session_scope
from ..models import Alert, Flight, utcnow
from ..serializers import serialise_alert
from ..services.activity import log_activity
from ..services.alerts import unread_count
from ..services.monitor import run_scan
from ..utils import as_int

bp = Blueprint("alerts", __name__)


def _flight_numbers(db, alerts) -> dict:
    ids = {a.flight_id for a in alerts if a.flight_id}
    if not ids:
        return {}
    return {f.id: f.flight_no for f in db.query(Flight).filter(Flight.id.in_(ids)).all()}


@bp.get("/alerts")
@login_required
def index():
    severity = request.args.get("severity", "")
    status = request.args.get("status", "open")
    scan_summary = run_scan()
    with read_session() as db:
        query = db.query(Alert)
        if severity in {"info", "warning", "critical"}:
            query = query.filter(Alert.severity == severity)
        if status in {"open", "resolved"}:
            query = query.filter(Alert.status == status)
        alerts = query.order_by(Alert.created_at.desc()).limit(120).all()
        alerts.sort(key=lambda a: (SEVERITY_ORDER.get(a.severity, 3), -a.created_at.timestamp()))
        numbers = _flight_numbers(db, alerts)
        # One query for every counter in the summary bar.
        open_case = Alert.status == "open"
        row = db.query(
            func.count(case((open_case, 1))),
            func.count(case(((open_case) & (Alert.severity == "critical"), 1))),
            func.count(case(((open_case) & (Alert.severity == "warning"), 1))),
            func.count(case(((open_case) & (Alert.severity == "info"), 1))),
            func.count(case(((Alert.is_read.is_(False)) & open_case, 1))),
            func.count(case((Alert.status == "resolved", 1))),
        ).one()
        counts = {
            "open": row[0],
            "critical": row[1],
            "warning": row[2],
            "info": row[3],
            "unread": row[4],
            "resolved": row[5],
        }
    return render_template(
        "pages/alerts.html",
        alerts=alerts,
        flight_numbers=numbers,
        counts=counts,
        scan_summary=scan_summary,
        filters={"severity": severity, "status": status},
    )


@bp.get("/api/alerts")
@login_required
def api_list():
    if VERCEL_RUNTIME:
        # The notification poll runs on every signed-in page, even on radar.
        run_scan()
    status = request.args.get("status", "open")
    severity = request.args.get("severity", "")
    limit = as_int(request.args.get("limit"), 20, 1, 100)
    with read_session() as db:
        query = db.query(Alert)
        if status in {"open", "resolved"}:
            query = query.filter(Alert.status == status)
        if severity in {"info", "warning", "critical"}:
            query = query.filter(Alert.severity == severity)
        alerts = query.order_by(Alert.created_at.desc()).limit(limit).all()
        numbers = _flight_numbers(db, alerts)
        return jsonify(
            {
                "ok": True,
                "alerts": [serialise_alert(a, numbers.get(a.flight_id)) for a in alerts],
                "unread": unread_count(db),
            }
        )


@bp.post("/api/alerts/scan")
@login_required
def api_scan():
    result = run_scan(force=True)
    return jsonify(
        {
            "ok": True,
            "message": f"Scan complete: {result['created']} new, {result['resolved']} resolved, "
                       f"{result['open']} open alerts.",
        }
    )


@bp.patch("/api/alerts/<alert_id>")
@login_required
def api_update(alert_id: str):
    payload = request.get_json(silent=True) or {}
    user = current_user()
    with session_scope() as db:
        alert = db.get(Alert, alert_id)
        if not alert:
            return jsonify({"ok": False, "error": "Alert not found."}), 404
        if "is_read" in payload:
            alert.is_read = bool(payload["is_read"])
        if payload.get("status") == "resolved":
            alert.status = "resolved"
            alert.is_read = True
            alert.resolved_at = utcnow()
            alert.resolved_by = user.full_name if user else "System"
            log_activity(db, user, "alert.resolve", "alert", alert.id, f"Resolved alert: {alert.title}")
        elif payload.get("status") == "open":
            alert.status = "open"
            alert.resolved_at = None
            alert.resolved_by = None
        return jsonify(
            {
                "ok": True,
                "message": "Alert resolved." if alert.status == "resolved" else "Alert updated.",
            }
        )


@bp.post("/api/alerts/read-all")
@login_required
def api_read_all():
    user = current_user()
    with session_scope() as db:
        updated = 0
        for alert in db.query(Alert).filter(Alert.is_read.is_(False)).all():
            alert.is_read = True
            updated += 1
        log_activity(db, user, "alert.read", "alert", None, f"Marked {updated} alerts as read.")
        return jsonify({"ok": True, "message": f"{updated} alert(s) marked as read."})
