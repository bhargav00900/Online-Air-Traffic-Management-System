"""Navigation, status labels and simulation state rules."""

# Re-exported enumerations so route modules have a single import path.
from .models import (  # noqa: F401  (re-export)
    FLIGHT_STATUSES,
    INSTRUCTION_CATEGORIES,
    ROLES,
    RUNWAY_STATUSES,
)

NAV_ITEMS = [
    ("dashboard.index", "Dashboard", "grid", False),
    ("flights.index", "Flight Management", "plane", False),
    ("flights.arrivals", "Arrivals", "arrival", False),
    ("flights.departures", "Departures", "departure", False),
    ("runways.index", "Runway Management", "runway", False),
    ("radar.index", "Air Traffic Radar", "radar", False),
    ("atc.index", "ATC Instructions", "radio", False),
    ("weather.index", "Weather & NOTAM", "cloud", False),
    ("alerts.index", "Alerts & Conflicts", "bell", False),
    ("reports.index", "Flight Reports", "report", False),
    ("logs.index", "Activity Logs", "list", False),
    ("admin.index", "User Management", "users", True),
    ("settings.index", "Settings", "settings", False),
]

STATUS_LABELS = {
    "scheduled": "Scheduled",
    "boarding": "Boarding",
    "taxiing": "Taxiing",
    "departed": "Departed",
    "in_air": "In Air",
    "approaching": "Approaching",
    "landing": "Landing",
    "landed": "Landed",
    "delayed": "Delayed",
    "cancelled": "Cancelled",
    "diverted": "Diverted",
}

RUNWAY_LABELS = {
    "available": "Available",
    "reserved": "Reserved",
    "occupied": "Occupied",
    "maintenance": "Under Maintenance",
    "closed": "Closed",
}

CATEGORY_LABELS = {
    "departure_clearance": "Departure clearance",
    "landing_clearance": "Landing clearance",
    "hold_position": "Hold position",
    "runway_assignment": "Runway assignment",
    "taxi_instruction": "Taxi instruction",
    "standby": "Standby",
    "general": "General communication",
}

# Educational simulation rules: which status changes are sensible.
ALLOWED_TRANSITIONS = {
    "scheduled": {"boarding", "taxiing", "delayed", "cancelled", "in_air"},
    "boarding": {"taxiing", "delayed", "cancelled", "departed"},
    "taxiing": {"departed", "delayed", "cancelled", "boarding"},
    "departed": {"in_air", "diverted", "delayed", "landed"},
    "in_air": {"approaching", "diverted", "delayed", "landing"},
    "approaching": {"landing", "diverted", "delayed"},
    "landing": {"landed", "diverted"},
    "landed": set(),
    "delayed": {"scheduled", "boarding", "taxiing", "departed", "in_air", "cancelled"},
    "cancelled": {"scheduled"},
    "diverted": {"scheduled"},
}

TERMINAL_STATUSES = {"landed", "cancelled", "diverted"}
ACTIVE_STATUSES = {"boarding", "taxiing", "departed", "in_air", "approaching", "landing"}

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}
