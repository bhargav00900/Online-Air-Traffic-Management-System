"""Activity log viewer (audit trail)."""

from flask import Blueprint, render_template, request

from ..auth import login_required
from ..db import session_scope
from ..models import ActivityLog
from ..utils import as_int

bp = Blueprint("logs", __name__)
PER_PAGE = 25


@bp.get("/activity")
@login_required
def index():
    search = (request.args.get("q") or "").strip()
    entity = request.args.get("entity", "")
    page = max(1, as_int(request.args.get("page"), 1))
    with session_scope() as db:
        query = db.query(ActivityLog)
        if search:
            like = f"%{search}%"
            query = query.filter(
                ActivityLog.actor_name.ilike(like)
                | ActivityLog.action.ilike(like)
                | ActivityLog.details.ilike(like)
            )
        if entity:
            query = query.filter(ActivityLog.entity_type == entity)
        total = query.count()
        pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
        page = min(page, pages)
        entries = (
            query.order_by(ActivityLog.created_at.desc())
            .offset((page - 1) * PER_PAGE)
            .limit(PER_PAGE)
            .all()
        )
        entities = [
            row[0]
            for row in db.query(ActivityLog.entity_type).distinct().order_by(ActivityLog.entity_type).all()
        ]
    return render_template(
        "pages/activity.html",
        entries=entries,
        total=total,
        page=page,
        pages=pages,
        entities=entities,
        filters={"q": search, "entity": entity},
    )
