"""Relational schema for OATMS.

Works on SQLite (offline demo) and PostgreSQL (Supabase).
All timestamps are stored as naive UTC datetimes.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def uid() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


ROLES = ("admin", "controller")

FLIGHT_STATUSES = (
    "scheduled",
    "boarding",
    "taxiing",
    "departed",
    "in_air",
    "approaching",
    "landing",
    "landed",
    "delayed",
    "cancelled",
    "diverted",
)

RUNWAY_STATUSES = ("available", "reserved", "occupied", "maintenance", "closed")

INSTRUCTION_CATEGORIES = (
    "departure_clearance",
    "landing_clearance",
    "hold_position",
    "runway_assignment",
    "taxi_instruction",
    "standby",
    "general",
)


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(String(32), primary_key=True, default=uid)
    username = Column(String(24), nullable=False, unique=True)
    email = Column(String(255), nullable=False, unique=True)
    full_name = Column(String(120), nullable=False)
    role = Column(String(20), nullable=False, default="controller")
    # Only used when AUTH_MODE=local (offline demo). Supabase Auth owns passwords in cloud mode.
    password_hash = Column(String(255), nullable=True)
    auth_provider = Column(String(20), nullable=False, default="local")
    is_active = Column(Boolean, nullable=False, default=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class Airport(Base):
    __tablename__ = "airports"

    id = Column(String(32), primary_key=True, default=uid)
    icao = Column(String(4), nullable=False, unique=True)
    iata = Column(String(3), nullable=False)
    name = Column(String(120), nullable=False)
    city = Column(String(80), nullable=False)
    country = Column(String(80), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class Runway(Base):
    __tablename__ = "runways"

    id = Column(String(32), primary_key=True, default=uid)
    ident = Column(String(10), nullable=False, unique=True)
    length_m = Column(Integer, nullable=False, default=3000)
    width_m = Column(Integer, nullable=False, default=45)
    surface = Column(String(30), nullable=False, default="Asphalt")
    ils_equipped = Column(Boolean, nullable=False, default=True)
    status = Column(String(20), nullable=False, default="available")
    # Logical reference to flights.id (kept without a hard FK to avoid a circular
    # dependency between runways and flights during table creation).
    assigned_flight_id = Column(String(32), nullable=True, index=True)
    allocated_at = Column(DateTime, nullable=True)
    remarks = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class Flight(Base):
    __tablename__ = "flights"

    id = Column(String(32), primary_key=True, default=uid)
    flight_no = Column(String(10), nullable=False, unique=True)
    airline = Column(String(80), nullable=False)
    aircraft_type = Column(String(40), nullable=False, default="A320")
    origin = Column(String(8), nullable=False)
    destination = Column(String(8), nullable=False)
    direction = Column(String(12), nullable=False, default="departure")  # arrival | departure
    scheduled_departure = Column(DateTime, nullable=True)
    scheduled_arrival = Column(DateTime, nullable=True)
    actual_departure = Column(DateTime, nullable=True)
    actual_arrival = Column(DateTime, nullable=True)
    runway_id = Column(String(32), ForeignKey("runways.id"), nullable=True)
    gate = Column(String(10), nullable=True)
    altitude_ft = Column(Integer, nullable=False, default=0)
    speed_kts = Column(Integer, nullable=False, default=0)
    status = Column(String(20), nullable=False, default="scheduled")
    remarks = Column(Text, nullable=True)
    archived = Column(Boolean, nullable=False, default=False)
    is_demo = Column(Boolean, nullable=False, default=True)
    created_by = Column(String(32), ForeignKey("profiles.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        Index("ix_flights_status", "status"),
        Index("ix_flights_scheduled_departure", "scheduled_departure"),
        Index("ix_flights_direction", "direction"),
        Index("ix_flights_archived_updated", "archived", "updated_at"),
    )


class RunwayAllocation(Base):
    __tablename__ = "runway_allocations"

    id = Column(String(32), primary_key=True, default=uid)
    runway_id = Column(String(32), ForeignKey("runways.id"), nullable=False)
    flight_id = Column(String(32), ForeignKey("flights.id"), nullable=False)
    allocated_by = Column(String(32), ForeignKey("profiles.id"), nullable=True)
    allocated_by_name = Column(String(120), nullable=True)
    allocated_at = Column(DateTime, nullable=False, default=utcnow)
    released_at = Column(DateTime, nullable=True)
    status = Column(String(20), nullable=False, default="active")  # active | released
    remarks = Column(Text, nullable=True)

    __table_args__ = (Index("ix_alloc_runway_status", "runway_id", "status"),)


class ATCInstruction(Base):
    __tablename__ = "atc_instructions"

    id = Column(String(32), primary_key=True, default=uid)
    flight_id = Column(String(32), ForeignKey("flights.id"), nullable=False)
    controller_id = Column(String(32), ForeignKey("profiles.id"), nullable=True)
    controller_name = Column(String(120), nullable=True)
    category = Column(String(40), nullable=False, default="general")
    instruction = Column(Text, nullable=False)
    remarks = Column(Text, nullable=True)
    acknowledged = Column(Boolean, nullable=False, default=False)
    acknowledged_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        Index("ix_atc_flight", "flight_id"),
        Index("ix_atc_ack_created", "acknowledged", "created_at"),
    )


class WeatherRecord(Base):
    __tablename__ = "weather_records"

    id = Column(String(32), primary_key=True, default=uid)
    airport_code = Column(String(8), nullable=False, default="PBLX")
    temperature_c = Column(Float, nullable=False, default=24.0)
    wind_speed_kt = Column(Integer, nullable=False, default=8)
    wind_direction = Column(Integer, nullable=False, default=270)
    visibility_km = Column(Float, nullable=False, default=10.0)
    humidity_pct = Column(Integer, nullable=False, default=55)
    pressure_hpa = Column(Integer, nullable=False, default=1013)
    conditions = Column(String(60), nullable=False, default="Clear")
    advisory = Column(Text, nullable=True)
    source = Column(String(20), nullable=False, default="simulated")
    observed_at = Column(DateTime, nullable=False, default=utcnow)
    recorded_by = Column(String(32), ForeignKey("profiles.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class Notam(Base):
    __tablename__ = "notams"

    id = Column(String(32), primary_key=True, default=uid)
    airport_code = Column(String(8), nullable=False, default="PBLX")
    reference = Column(String(24), nullable=False, unique=True)
    category = Column(String(40), nullable=False, default="general")
    severity = Column(String(20), nullable=False, default="info")
    body = Column(Text, nullable=False)
    starts_at = Column(DateTime, nullable=False, default=utcnow)
    ends_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by = Column(String(32), ForeignKey("profiles.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(String(32), primary_key=True, default=uid)
    severity = Column(String(20), nullable=False, default="info")  # info | warning | critical
    category = Column(String(40), nullable=False, default="operations")
    title = Column(String(140), nullable=False)
    message = Column(Text, nullable=False)
    flight_id = Column(String(32), ForeignKey("flights.id"), nullable=True)
    dedupe_key = Column(String(160), nullable=True)
    status = Column(String(20), nullable=False, default="open")  # open | resolved
    is_read = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    resolved_at = Column(DateTime, nullable=True)
    resolved_by = Column(String(120), nullable=True)

    __table_args__ = (
        Index("ix_alerts_status", "status"),
        Index(
            "ux_alerts_dedupe",
            "dedupe_key",
            unique=True,
            sqlite_where=text("dedupe_key IS NOT NULL"),
            postgresql_where=text("dedupe_key IS NOT NULL"),
        ),
    )


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id = Column(String(32), primary_key=True, default=uid)
    actor_id = Column(String(32), nullable=True)
    actor_name = Column(String(120), nullable=False, default="system")
    action = Column(String(80), nullable=False)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(60), nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (Index("ix_activity_created", "created_at"),)


class ReportHistory(Base):
    __tablename__ = "report_history"

    id = Column(String(32), primary_key=True, default=uid)
    generated_by = Column(String(32), ForeignKey("profiles.id"), nullable=True)
    generated_by_name = Column(String(120), nullable=False)
    report_type = Column(String(40), nullable=False)
    filters_json = Column(Text, nullable=True)
    record_count = Column(Integer, nullable=False, default=0)
    filename = Column(String(160), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (Index("ix_reports_created", "created_at"),)


class PasswordReset(Base):
    """Single-use recovery token. Used only in offline (local auth) mode."""

    __tablename__ = "password_resets"

    id = Column(String(32), primary_key=True, default=uid)
    user_id = Column(String(32), ForeignKey("profiles.id"), nullable=False)
    token_hash = Column(String(128), nullable=False, unique=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class UserPreference(Base):
    __tablename__ = "user_preferences"

    user_id = Column(String(32), ForeignKey("profiles.id"), primary_key=True)
    theme = Column(String(10), nullable=False, default="dark")  # dark | light
    time_format = Column(String(10), nullable=False, default="24h")  # 24h | 12h
    timezone_label = Column(String(60), nullable=False, default="UTC")
    email_alerts = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (UniqueConstraint("user_id", name="uq_preferences_user"),)
