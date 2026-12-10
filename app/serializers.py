"""JSON serialisers for the REST API."""

from .constants import CATEGORY_LABELS, RUNWAY_LABELS, STATUS_LABELS
from .models import utcnow
from .utils import iso


def serialise_flight(flight, runway_map: dict | None = None) -> dict:
    runway_ident = None
    if flight.runway_id and runway_map:
        runway_ident = runway_map.get(flight.runway_id)
    delay = 0
    if flight.status == "delayed" and flight.scheduled_departure:
        delay = max(0, int((utcnow() - flight.scheduled_departure).total_seconds() // 60))
    return {
        "id": flight.id,
        "flight_no": flight.flight_no,
        "airline": flight.airline,
        "aircraft_type": flight.aircraft_type,
        "origin": flight.origin,
        "destination": flight.destination,
        "direction": flight.direction,
        "scheduled_departure": iso(flight.scheduled_departure),
        "scheduled_arrival": iso(flight.scheduled_arrival),
        "actual_departure": iso(flight.actual_departure),
        "actual_arrival": iso(flight.actual_arrival),
        "runway_id": flight.runway_id,
        "runway_ident": runway_ident,
        "gate": flight.gate,
        "altitude_ft": flight.altitude_ft,
        "speed_kts": flight.speed_kts,
        "status": flight.status,
        "status_label": STATUS_LABELS.get(flight.status, flight.status.title()),
        "remarks": flight.remarks or "",
        "archived": bool(flight.archived),
        "delay_minutes": delay,
        "created_at": iso(flight.created_at),
        "updated_at": iso(flight.updated_at),
    }


def serialise_runway(runway, flight_no: str | None = None) -> dict:
    return {
        "id": runway.id,
        "ident": runway.ident,
        "length_m": runway.length_m,
        "width_m": runway.width_m,
        "surface": runway.surface,
        "ils_equipped": bool(runway.ils_equipped),
        "status": runway.status,
        "status_label": RUNWAY_LABELS.get(runway.status, runway.status.title()),
        "assigned_flight_id": runway.assigned_flight_id,
        "assigned_flight_no": flight_no,
        "allocated_at": iso(runway.allocated_at),
        "remarks": runway.remarks or "",
        "created_at": iso(runway.created_at),
        "updated_at": iso(runway.updated_at),
    }


def serialise_allocation(allocation, runway_ident: str, flight_no: str) -> dict:
    return {
        "id": allocation.id,
        "runway_ident": runway_ident,
        "flight_no": flight_no,
        "status": allocation.status,
        "allocated_at": iso(allocation.allocated_at),
        "released_at": iso(allocation.released_at),
        "allocated_by_name": allocation.allocated_by_name,
        "remarks": allocation.remarks or "",
    }


def serialise_instruction(item, flight_no: str | None = None) -> dict:
    return {
        "id": item.id,
        "flight_id": item.flight_id,
        "flight_no": flight_no,
        "category": item.category,
        "category_label": CATEGORY_LABELS.get(item.category, item.category.replace("_", " ").title()),
        "instruction": item.instruction,
        "remarks": item.remarks or "",
        "controller_name": item.controller_name or "System",
        "acknowledged": bool(item.acknowledged),
        "acknowledged_at": iso(item.acknowledged_at),
        "created_at": iso(item.created_at),
    }


def serialise_alert(alert, flight_no: str | None = None) -> dict:
    return {
        "id": alert.id,
        "severity": alert.severity,
        "category": alert.category,
        "title": alert.title,
        "message": alert.message,
        "flight_id": alert.flight_id,
        "flight_no": flight_no,
        "status": alert.status,
        "is_read": bool(alert.is_read),
        "created_at": iso(alert.created_at),
        "resolved_at": iso(alert.resolved_at),
        "resolved_by": alert.resolved_by,
    }


def serialise_notam(notam, creator: str | None = None) -> dict:
    return {
        "id": notam.id,
        "reference": notam.reference,
        "airport_code": notam.airport_code,
        "category": notam.category,
        "severity": notam.severity,
        "body": notam.body,
        "starts_at": iso(notam.starts_at),
        "ends_at": iso(notam.ends_at),
        "is_active": bool(notam.is_active),
        "created_by_name": creator,
        "created_at": iso(notam.created_at),
    }


def serialise_weather(record) -> dict:
    return {
        "id": record.id,
        "airport_code": record.airport_code,
        "temperature_c": record.temperature_c,
        "wind_speed_kt": record.wind_speed_kt,
        "wind_direction": record.wind_direction,
        "visibility_km": record.visibility_km,
        "humidity_pct": record.humidity_pct,
        "pressure_hpa": record.pressure_hpa,
        "conditions": record.conditions,
        "advisory": record.advisory or "",
        "source": record.source,
        "observed_at": iso(record.observed_at),
    }
