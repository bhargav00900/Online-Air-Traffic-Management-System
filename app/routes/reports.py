"""Flight reports: preview, PDF download and CSV export."""

import csv
from io import StringIO

from flask import Blueprint, Response, jsonify, render_template, request, send_file

from ..auth import current_user, login_required
from ..constants import FLIGHT_STATUSES, STATUS_LABELS
from ..db import read_session, session_scope
from ..models import Flight, ReportHistory, Runway
from ..services.activity import log_activity
from ..services.reports import PRESETS, build_report
from ..utils import iso

bp = Blueprint("reports", __name__)


@bp.get("/reports")
@login_required
def index():
    args = request.args
    with read_session() as db:
        report = build_report(db, args)
        history = (
            db.query(ReportHistory).order_by(ReportHistory.created_at.desc()).limit(12).all()
        )
        runways = db.query(Runway).order_by(Runway.ident).all()
        flight_numbers = [
            row[0] for row in db.query(Flight.flight_no).order_by(Flight.flight_no).limit(200).all()
        ]
    return render_template(
        "pages/reports.html",
        report=report,
        history=history,
        runways=runways,
        flight_numbers=flight_numbers,
        presets=PRESETS,
        statuses=[(key, label) for key, label in STATUS_LABELS.items() if key in FLIGHT_STATUSES],
        query_string=request.query_string.decode("utf-8"),
        requested=args,
    )


def _filename(report: dict, extension: str) -> str:
    stamp = report["generated_at"].strftime("%Y%m%d-%H%M")
    slug = report["preset"]
    if report["preset"] == "single" and report["flights"]:
        slug = report["flights"][0].flight_no.lower()
    return f"oatms-{slug}-report-{stamp}.{extension}"


@bp.get("/reports/pdf")
@login_required
def pdf():
    from ..services.pdf import build_pdf

    user = current_user()
    with session_scope() as db:
        report = build_report(db, request.args)
        filename = _filename(report, "pdf")
        generated_by = user.full_name if user else "OATMS"
        payload = build_pdf(report, generated_by)
        db.add(
            ReportHistory(
                generated_by=user.id if user else None,
                generated_by_name=generated_by,
                report_type=report["preset"],
                filters_json=str(dict(request.args)),
                record_count=report["summary"]["total"],
                filename=filename,
            )
        )
        log_activity(db, user, "report.pdf", "report", None,
                     f"Generated PDF report '{report['title']}' with {report['summary']['total']} records.")

    from io import BytesIO

    return send_file(
        BytesIO(payload),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@bp.get("/reports/csv")
@login_required
def csv_export():
    user = current_user()
    with session_scope() as db:
        report = build_report(db, request.args)
        filename = _filename(report, "csv")
        buffer = StringIO()
        writer = csv.writer(buffer)
        writer.writerow([
            "Flight", "Airline", "Aircraft", "Origin", "Destination", "Operation",
            "Scheduled departure (UTC)", "Scheduled arrival (UTC)",
            "Actual departure (UTC)", "Actual arrival (UTC)",
            "Runway", "Gate", "Status", "Remarks",
        ])
        for flight in report["flights"]:
            writer.writerow([
                flight.flight_no, flight.airline, flight.aircraft_type, flight.origin, flight.destination,
                flight.direction,
                flight.scheduled_departure or "", flight.scheduled_arrival or "",
                flight.actual_departure or "", flight.actual_arrival or "",
                report["runways"].get(flight.runway_id, ""), flight.gate or "",
                STATUS_LABELS.get(flight.status, flight.status), (flight.remarks or "").replace("\n", " "),
            ])
        db.add(
            ReportHistory(
                generated_by=user.id if user else None,
                generated_by_name=user.full_name if user else "OATMS",
                report_type=report["preset"] + "-csv",
                filters_json=str(dict(request.args)),
                record_count=report["summary"]["total"],
                filename=filename,
            )
        )
        log_activity(db, user, "report.csv", "report", None,
                     f"Exported CSV report with {report['summary']['total']} records.")

    return Response(
        buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@bp.get("/api/reports/history")
@login_required
def api_history():
    with read_session() as db:
        rows = db.query(ReportHistory).order_by(ReportHistory.created_at.desc()).limit(50).all()
        return jsonify(
            {
                "ok": True,
                "reports": [
                    {
                        "id": row.id,
                        "name": row.generated_by_name,
                        "type": row.report_type,
                        "records": row.record_count,
                        "filename": row.filename,
                        "created_at": iso(row.created_at),
                    }
                    for row in rows
                ],
            }
        )
