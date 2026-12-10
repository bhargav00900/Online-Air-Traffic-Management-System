"""Simulated ATC instruction management."""

from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import case, func

from ..auth import admin_required, current_user, login_required
from ..constants import CATEGORY_LABELS, INSTRUCTION_CATEGORIES
from ..db import read_session, session_scope
from ..models import ATCInstruction, Flight, utcnow
from ..serializers import serialise_instruction
from ..services.activity import log_activity
from ..utils import as_int, iso

bp = Blueprint("atc", __name__)


@bp.get("/instructions")
@login_required
def index():
    category = request.args.get("category", "")
    query_text = (request.args.get("q") or "").strip()
    ack = request.args.get("ack", "")
    page = max(1, as_int(request.args.get("page"), 1))
    per_page = 15

    with read_session() as db:
        query = db.query(ATCInstruction)
        if category in INSTRUCTION_CATEGORIES:
            query = query.filter(ATCInstruction.category == category)
        if ack == "pending":
            query = query.filter(ATCInstruction.acknowledged.is_(False))
        elif ack == "acknowledged":
            query = query.filter(ATCInstruction.acknowledged.is_(True))
        if query_text:
            like = f"%{query_text}%"
            flight_ids = [
                row.id for row in db.query(Flight).filter(Flight.flight_no.ilike(like)).limit(100).all()
            ]
            query = query.filter(ATCInstruction.instruction.ilike(like) | ATCInstruction.flight_id.in_(flight_ids or [""]))

        total = query.count()
        pages = max(1, (total + per_page - 1) // per_page)
        page = min(page, pages)
        items = (
            query.order_by(ATCInstruction.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        flights = (
            db.query(Flight)
            .filter(Flight.archived.is_(False))
            .order_by(Flight.scheduled_departure.desc())
            .limit(150)
            .all()
        )
        numbers = {f.id: f.flight_no for f in flights}
        missing_ids = {item.flight_id for item in items if item.flight_id not in numbers}
        if missing_ids:
            for flight in db.query(Flight).filter(Flight.id.in_(missing_ids)).all():
                numbers[flight.id] = flight.flight_no

        counts = db.query(
            func.count(ATCInstruction.id),
            func.count(case((ATCInstruction.acknowledged.is_(False), 1))),
            func.count(case((ATCInstruction.acknowledged.is_(True), 1))),
        ).one()
        summaries = {
            "total": counts[0],
            "pending": counts[1],
            "acknowledged": counts[2],
        }

        history = [
            {
                "id": item.id,
                "flight_no": numbers.get(item.flight_id, "—"),
                "category": CATEGORY_LABELS.get(item.category, item.category),
                "instruction": item.instruction,
                "remarks": item.remarks,
                "controller": item.controller_name or "System",
                "acknowledged": item.acknowledged,
                "created_at": iso(item.created_at),
            }
            for item in items
        ]

    return render_template(
        "pages/instructions.html",
        items=items,
        history=history,
        flights=flights,
        flight_numbers=numbers,
        summaries=summaries,
        page=page,
        pages=pages,
        total=total,
        filters={"category": category, "q": query_text, "ack": ack},
    )


@bp.post("/api/instructions")
@login_required
def api_create():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    flight_id = str(payload.get("flight_id", "")).strip()
    category = str(payload.get("category", "general"))
    text = str(payload.get("instruction", "")).strip()[:600]
    remarks = str(payload.get("remarks", "")).strip()[:400]

    if not flight_id:
        return jsonify({"ok": False, "error": "Select the flight for this instruction.", "field": "flight_id"}), 422
    if category not in INSTRUCTION_CATEGORIES:
        return jsonify({"ok": False, "error": "Select a valid instruction category.", "field": "category"}), 422
    if len(text) < 4:
        return jsonify({"ok": False, "error": "Write the instruction text.", "field": "instruction"}), 422

    with session_scope() as db:
        flight = db.get(Flight, flight_id)
        if not flight:
            return jsonify({"ok": False, "error": "Flight not found.", "field": "flight_id"}), 404
        item = ATCInstruction(
            flight_id=flight.id,
            controller_id=user.id if user else None,
            controller_name=user.full_name if user else "System",
            category=category,
            instruction=text,
            remarks=remarks or None,
        )
        db.add(item)
        db.flush()
        log_activity(db, user, "instruction.create", "atc_instruction", item.id,
                     f"{CATEGORY_LABELS.get(category, category)} issued for {flight.flight_no}.")
        return jsonify({"ok": True, "message": f"Instruction logged for {flight.flight_no}."})


@bp.post("/api/instructions/<instruction_id>/acknowledge")
@login_required
def api_acknowledge(instruction_id: str):
    payload = request.get_json(silent=True) or {}
    acknowledge = payload.get("acknowledged", True)
    user = current_user()
    with session_scope() as db:
        item = db.get(ATCInstruction, instruction_id)
        if not item:
            return jsonify({"ok": False, "error": "Instruction not found."}), 404
        item.acknowledged = bool(acknowledge)
        item.acknowledged_at = utcnow() if item.acknowledged else None
        item.updated_at = utcnow()
        log_activity(db, user, "instruction.ack", "atc_instruction", item.id,
                     "Instruction acknowledged." if item.acknowledged else "Acknowledgement withdrawn.")
        return jsonify(
            {
                "ok": True,
                "message": "Instruction acknowledged." if item.acknowledged else "Acknowledgement withdrawn.",
            }
        )


@bp.delete("/api/instructions/<instruction_id>")
@admin_required
def api_delete(instruction_id: str):
    user = current_user()
    with session_scope() as db:
        item = db.get(ATCInstruction, instruction_id)
        if not item:
            return jsonify({"ok": False, "error": "Instruction not found."}), 404
        db.delete(item)
        log_activity(db, user, "instruction.delete", "atc_instruction", instruction_id,
                     "Instruction record deleted by administrator.")
        return jsonify({"ok": True, "message": "Instruction deleted."})
