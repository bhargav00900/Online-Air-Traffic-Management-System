"""Runway allocation rules for the simulation."""

from datetime import timedelta

from ..models import Flight, Runway, RunwayAllocation, utcnow

BLOCKING_STATUSES = ("cancelled", "landed", "diverted")


def allocation_conflict(db, runway_id: str, flight_id: str) -> str | None:
    """Return a human readable conflict message, or None when the allocation is safe."""
    runway = db.get(Runway, runway_id)
    if not runway:
        return "That runway does not exist."
    flight = db.get(Flight, flight_id)
    if not flight:
        return "That flight does not exist."

    if runway.status == "closed":
        return f"Runway {runway.ident} is closed and cannot accept an allocation."
    if runway.status == "maintenance":
        return f"Runway {runway.ident} is under maintenance and cannot accept an allocation."
    if flight.status in BLOCKING_STATUSES:
        return f"Flight {flight.flight_no} is {flight.status} and cannot hold a runway."

    if runway.assigned_flight_id and runway.assigned_flight_id != flight.id:
        other = db.get(Flight, runway.assigned_flight_id)
        other_no = other.flight_no if other else "another flight"
        return f"Conflict: runway {runway.ident} is already allocated to {other_no}."

    mine = flight.scheduled_departure or flight.scheduled_arrival
    others = (
        db.query(Flight)
        .filter(
            Flight.runway_id == runway_id,
            Flight.id != flight.id,
            Flight.status.notin_(BLOCKING_STATUSES),
        )
        .all()
    )
    for other in others:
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
        .filter(RunwayAllocation.runway_id == runway.id, RunwayAllocation.status == "active")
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
