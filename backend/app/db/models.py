"""ORM tables (spec §6). All datetimes are stored as naive UTC.

Records that come from the Demo Dataset carry is_demo = True (spec §5.7). Because demo and real
rows may coexist (Session 10 must be able to switch back to demo), the uniqueness of
energy_readings.ts_utc, daily_results.date and anomaly_cases.date is enforced per is_demo value
(see docs/ASSUMPTIONS.md).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    avatar_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class SystemSettings(Base):
    __tablename__ = "system_settings"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    panel_count: Mapped[int] = mapped_column(Integer, nullable=False)
    capacity_kwp: Mapped[float] = mapped_column(Float, nullable=False)
    location: Mapped[str] = mapped_column(String(64), nullable=False)
    tariff_type: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class EnergyReading(Base):
    __tablename__ = "energy_readings"
    __table_args__ = (UniqueConstraint("ts_utc", "is_demo", name="uq_energy_readings_ts_demo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts_utc: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)  # end of interval
    local_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    source_day: Mapped[str | None] = mapped_column(String(32), nullable=True)
    expected_kwh_per_kwp: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_kwh_per_kwp: Mapped[float | None] = mapped_column(Float, nullable=True)
    irradiance: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class DailyResult(Base):
    __tablename__ = "daily_results"
    __table_args__ = (UniqueConstraint("date", "is_demo", name="uq_daily_results_date_demo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_kwh_per_kwp: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_kwh_per_kwp: Mapped[float | None] = mapped_column(Float, nullable=True)
    drop_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    band: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AnomalyCase(Base):
    __tablename__ = "anomaly_cases"
    __table_args__ = (UniqueConstraint("date", "is_demo", name="uq_anomaly_cases_date_demo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    drop_pct: Mapped[float] = mapped_column(Float, nullable=False)
    band: Mapped[str] = mapped_column(String(16), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Inspection(Base):
    __tablename__ = "inspections"
    # request_id: client-generated id of the analyze request (duplicate protection, spec §5.6). Added in
    # Session 4; app/db/migrations.py adds it to databases created earlier.
    __table_args__ = (Index("ix_inspections_request_id", "request_id", unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    class_name: Mapped[str] = mapped_column("class", String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)  # percent
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Session 16: which panel of the system the photo shows (1..panel_count). None: an analysis stored before
    # Session 16 (counted as panel 1, the single "inspected panel" of Sessions 14-15) or a Demo Dataset row.
    panel_number: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PanelAssessment(Base):
    """Session 14: the photo assessment stored with a VALID analysis (app.services.photo_assessment). A new table
    (create_all adds it to an existing database; no existing table or row changes). Inspections made before Session 14
    have no row and never change expected energy."""

    __tablename__ = "panel_assessments"

    inspection_id: Mapped[int] = mapped_column(ForeignKey("inspections.id"), primary_key=True)
    area_pct: Mapped[float | None] = mapped_column(Float, nullable=True)     # approximate; None = not estimated
    area_method: Mapped[str] = mapped_column(String(32), nullable=False)
    panel_loss_pct: Mapped[float] = mapped_column(Float, nullable=False)     # energy loss of the inspected panel
    impact: Mapped[str] = mapped_column(String(32), nullable=False)          # photo_assessment.IMPACT_*
    similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    panel_share: Mapped[float] = mapped_column(Float, nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)  # Asia/Amman date of the analysis
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    # Session 15: an Electrical Fault confirmed independently, with the panel stopped (POST .../confirm-fault). From
    # the confirmation's local date on, the inspected panel's expected energy is 0 kWh. Added by a migration.
    fault_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fault_confirmed_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # "image" or "energy"
    dedupe_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Session 16: the panel a Physical Damage alert belongs to, and when it was resolved automatically (a later Clean
    # analysis of the same panel). A resolved alert is kept in the table but no longer listed as active.
    panel_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ConditionReset(Base):
    """Session 16: saving the System Settings restores the original expected energy. From `created_at` (local date
    `local_date`) on, every earlier image-derived panel condition stops counting; the analyses themselves are kept."""

    __tablename__ = "condition_resets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)


class ReportSnapshot(Base):
    __tablename__ = "report_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Meta(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
