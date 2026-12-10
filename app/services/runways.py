"""Runway allocation rules for the simulation."""

from datetime import timedelta

from ..models import Flight, Runway, RunwayAllocation, utcnow

BLOCKING_STATUSES = ("cancelled", "landed", "diverted")


def allocation_conflict(
    db,
    runway_id: str,
    flight_id: str | None = None,
    *,
    flight_time=None,
    flight_status: str | None = None,
) -> str | None:
    """Return a human readable conflict message, or None when the allocation is safe."""
    runway = db.get(Runway, runway_id)
    if not runway:
        return "That runway does not exist."

    if flight_id:
        flight = db.get(Flight, flight_id)
        if not flight:
            return "That flight does not exist."
        status = flight_status if flight_status is not None else flight.status
        mine = flight_time if flight_time is not None else (flight.scheduled_departure or flight.scheduled_arrival)
        label = f"Flight {flight.flight_no}"
    else:
        status = flight_status or "scheduled"
        mine = flight_time
        label = "This flight"

    if runway.status == "closed":
        return f"Runway {runway.ident} is closed and cannot accept an allocation."
    if runway.status == "maintenance":
        return f"Runway {runway.ident} is under maintenance and cannot accept an allocation."
    if status in BLOCKING_STATUSES:
        return f"{label} is {status} and cannot hold a runway."

    if runway.assigned_flight_id and runway.assigned_flight_id != flight_id:
        other = db.get(Flight, runway.assigned_flight_id)
        other_no = other.flight_no if other else "another flight"
        return f"Conflict: runway {runway.ident} is already allocated to {other_no}."
    if runway.status == "occupied" and not runway.assigned_flight_id:
        return f"Conflict: runway {runway.ident} is currently marked occupied."

    query = db.query(Flight).filter(
        Flight.runway_id == runway_id,
        Flight.archived.is_(False),
        Flight.status.notin_(BLOCKING_STATUSES),
    )
    if flight_id:
        query = query.filter(Flight.id != flight_id)
    for other in query.all():
        theirs = other.scheduled_departure or other.scheduled_arrival
        if mine and theirs and abs(mine - theirs) < timedelta(minutes=30):
            return (
                f"Conflict: runway {runway.ident} is reserved for {other.flight_no} within 30 minutes "
                f"of this flight's slot."
            )
    return None


def allocate(db, runway: Runway, flight: Flight, actor) -> str | None:
    conflict = allocation_conflict(db, runway.id, flight.id)
    if conflict:
        return conflict

    if flight.runway_id and flight.runway_id != runway.id:
        old_runway = db.get(Runway, flight.runway_id)
        if old_runway and old_runway.assigned_flight_id == flight.id:
            release(db, old_runway, actor, f"Reassigned {flight.flight_no} to runway {runway.ident}.")

    if runway.assigned_flight_id == flight.id and runway.status == "occupied":
        flight.runway_id = runway.id
        return None

    now = utcnow()
    if runway.assigned_flight_id and runway.assigned_flight_id != flight.id:
        previous = db.get(Flight, runway.assigned_flight_id)
        if previous:
            previous.runway_id = None

    runway.assigned_flight_id = flight.id
    runway.allocated_at = now
    runway.status = "occupied"
    runway.updated_at = now
    flight.runway_id = runway.id
    flight.updated_at = now

    for open_allocation in (
        db.query(RunwayAllocation)
        .filter(
            ((RunwayAllocation.runway_id == runway.id) | (RunwayAllocation.flight_id == flight.id)),
            RunwayAllocation.status == "active",
        )
        .all()
    ):
        open_allocation.status = "released"
        open_allocation.released_at = now

    db.add(
        RunwayAllocation(
            runway_id=runway.id,
            flight_id=flight.id,
            allocated_by=actor.id if actor else None,
            allocated_by_name=actor.full_name if actor else "System",
            allocated_at=now,
            status="active",
            remarks=f"Simulated allocation for {flight.flight_no}.",
        )
    )
    return None


def release(db, runway: Runway, actor, remarks: str = "Released by controller.") -> None:
    now = utcnow()
    if runway.assigned_flight_id:
        flight = db.get(Flight, runway.assigned_flight_id)
        if flight:
            flight.runway_id = None
            flight.updated_at = now
    runway.assigned_flight_id = None
    runway.allocated_at = None
    runway.status = "available"
    runway.updated_at = now

    for open_allocation in (
        db.query(RunwayAllocation)
        .filter(RunwayAllocation.runway_id == runway.id, RunwayAllocation.status == "active")
        .all()
    ):
        open_allocation.status = "released"
        open_allocation.released_at = now
        open_allocation.remarks = remarks
