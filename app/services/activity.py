"""Activity logging (audit trail)."""

from ..models import ActivityLog, Profile


def log_activity(db, user: Profile | None, action: str, entity_type: str, entity_id: str | None = None,
                 details: str | None = None) -> None:
    db.add(
        ActivityLog(
            actor_id=user.id if user else None,
            actor_name=user.username if user else "system",
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=(details or "")[:900],
        )
    )
