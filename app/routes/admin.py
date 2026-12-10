"""Administrator-only user management.

Role checks run on the server for every request, not only in the interface.
"""

from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import func

from ..auth import admin_required, current_user, profile_public
from ..db import read_session, session_scope
from ..models import ATCInstruction, Flight, Profile, RunwayAllocation, UserPreference, utcnow
from ..services.activity import log_activity

bp = Blueprint("admin", __name__)


@bp.get("/users")
@admin_required
def index():
    with read_session() as db:
        users = db.query(Profile).order_by(Profile.created_at.asc()).all()
        counts = {p.id: 0 for p in users}
        for creator_id, total in (
            db.query(Flight.created_by, func.count(Flight.id))
            .filter(Flight.created_by.isnot(None))
            .group_by(Flight.created_by)
            .all()
        ):
            if creator_id in counts:
                counts[creator_id] = total
        summaries = {
            "total": len(users),
            "admins": sum(1 for u in users if u.role == "admin"),
            "controllers": sum(1 for u in users if u.role == "controller"),
            "inactive": sum(1 for u in users if not u.is_active),
        }
    return render_template(
        "pages/users.html",
        users=users,
        flight_counts=counts,
        summaries=summaries,
        me=current_user(),
    )


@bp.get("/api/users")
@admin_required
def api_list():
    with read_session() as db:
        users = db.query(Profile).order_by(Profile.created_at.asc()).all()
        return jsonify({"ok": True, "users": [profile_public(u) for u in users]})


@bp.patch("/api/users/<user_id>")
@admin_required
def api_update(user_id: str):
    payload = request.get_json(silent=True) or {}
    actor = current_user()
    with session_scope() as db:
        target = db.get(Profile, user_id)
        if not target:
            return jsonify({"ok": False, "error": "User not found."}), 404

        if "role" in payload:
            role = str(payload["role"])
            if role not in {"admin", "controller"}:
                return jsonify({"ok": False, "error": "Select a valid role.", "field": "role"}), 422
            if target.id == actor.id and role != "admin":
                return jsonify({"ok": False, "error": "You cannot remove your own administrator role."}), 409
            if target.role == "admin" and role != "admin":
                admin_count = db.query(Profile).filter(Profile.role == "admin", Profile.is_active.is_(True)).count()
                if admin_count <= 1:
                    return jsonify({"ok": False, "error": "At least one administrator must remain."}), 409
            target.role = role
            log_activity(db, actor, "user.role", "profile", target.id,
                         f"Role changed to {role} for {target.username}.")

        if "is_active" in payload:
            active = bool(payload["is_active"])
            if target.id == actor.id and not active:
                return jsonify({"ok": False, "error": "You cannot disable your own account."}), 409
            if target.role == "admin" and not active:
                admin_count = db.query(Profile).filter(Profile.role == "admin", Profile.is_active.is_(True)).count()
                if admin_count <= 1:
                    return jsonify({"ok": False, "error": "At least one active administrator must remain."}), 409
            target.is_active = active
            log_activity(db, actor, "user.status", "profile", target.id,
                         f"Account {'enabled' if active else 'disabled'} for {target.username}.")

        if "full_name" in payload:
            name = str(payload["full_name"]).strip()[:120]
            if len(name) < 3:
                return jsonify({"ok": False, "error": "Enter a valid full name.", "field": "full_name"}), 422
            target.full_name = name

        target.updated_at = utcnow()
        return jsonify({"ok": True, "message": f"User {target.username} updated."})


@bp.delete("/api/users/<user_id>")
@admin_required
def api_delete(user_id: str):
    actor = current_user()
    with session_scope() as db:
        target = db.get(Profile, user_id)
        if not target:
            return jsonify({"ok": False, "error": "User not found."}), 404
        if target.id == actor.id:
            return jsonify({"ok": False, "error": "You cannot delete your own account."}), 409
        if target.role == "admin":
            return jsonify({"ok": False, "error": "Demote the administrator before deleting the account."}), 409
        if db.query(Flight).filter(Flight.created_by == target.id).first():
            return jsonify(
                {"ok": False, "error": "This user created flight records. Disable the account instead of deleting it."}
            ), 409
        username = target.username
        db.query(RunwayAllocation).filter(RunwayAllocation.allocated_by == target.id).update({"allocated_by": None})
        db.query(ATCInstruction).filter(ATCInstruction.controller_id == target.id).update({"controller_id": None})
        preferences = db.get(UserPreference, target.id)
        if preferences:
            db.delete(preferences)
        db.delete(target)
        log_activity(db, actor, "user.delete", "profile", user_id, f"Deleted account {username}.")
        return jsonify({"ok": True, "message": f"Account {username} deleted."})
