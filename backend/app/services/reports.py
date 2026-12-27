"""Reports (spec §9.6, Session 8). All calculations are done here; the frontend only formats.

The Recommendation combines the actions of every case of the period (Decision Engine, Session 9).

The report has exactly three sections: Energy Production, Analysis Results (Anomaly Detection + Image
Classification) and Losses & Recommendations, all over the same selected period: Last 30, 60 or 90 Days or a
custom From..To range (Asia/Amman local dates, inclusive). Every generated report with data is stored as a
snapshot (report_snapshots); the PDF is rendered from that snapshot only and never recalculated. Snapshots live
report_snapshot_hours (24) and are then deleted.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core import texts
from app.core.clock import ensure_utc, iso_utc, local_date, local_to_utc, to_naive_utc
from app.core.config import AppConfig
from app.db.models import Inspection, ReportSnapshot, SystemSettings
from app.services.calculations import period_loss_jod
from app.services.data_source import DataNotAvailable, DataSource
from app.services.decision import period_recommendation
from app.services.energy import summarise

log = logging.getLogger(__name__)



class ReportRequestInvalid(Exception):
    """User-facing message (HTTP 422)."""


class SnapshotNotFound(Exception):
    """Unknown snapshot, or one of another user (HTTP 404)."""


class SnapshotExpired(Exception):
    """The snapshot is older than report_snapshot_hours (HTTP 410)."""


@dataclass(frozen=True)
class ReportPeriod:
    kind: str  # "last_n_days" or "custom"
    start: date
    end: date
    days: int  # number of calendar days in the period, both ends included

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "days": self.days, "start": self.start.isoformat(), "end": self.end.isoformat()}


def _parse_day(value: Any) -> date:
    if not isinstance(value, str):
        raise ReportRequestInvalid(texts.MSG_REPORT_DATE_INVALID)
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ReportRequestInvalid(texts.MSG_REPORT_DATE_INVALID) from None


def resolve_period(body: Any, today: date) -> ReportPeriod:
    """The request body -> the exact period used (spec §7, §9.6).

    None or {} -> Last 30 Days; {"period": 30 | 60 | 90} -> the N days ending today, today included;
    {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"} -> From 00:00 through the end of To. Rules for every period:
    both dates required, From earlier than To, no future dates."""
    if body is None or body == {}:
        body = {"period": 30}
    if not isinstance(body, dict):
        raise ReportRequestInvalid(texts.MSG_REPORT_PERIOD_INVALID)
    keys = set(body)
    if keys == {"period"}:
        n = body["period"]
        if isinstance(n, bool) or not isinstance(n, int) or n not in texts.REPORT_PERIOD_DAYS:
            raise ReportRequestInvalid(texts.MSG_REPORT_PERIOD_INVALID)
        start, end = last_n_days(today, n)
        return ReportPeriod("last_n_days", start, end, n)
    if keys and keys <= {"from", "to"}:
        raw_from, raw_to = body.get("from"), body.get("to")
        if raw_from in (None, "") or raw_to in (None, ""):
            raise ReportRequestInvalid(texts.MSG_REPORT_DATES_REQUIRED)
        start, end = _parse_day(raw_from), _parse_day(raw_to)
        if start > today or end > today:
            raise ReportRequestInvalid(texts.MSG_REPORT_FUTURE_DATES)
        if start >= end:
            raise ReportRequestInvalid(texts.MSG_REPORT_FROM_BEFORE_TO)
        return ReportPeriod("custom", start, end, (end - start).days + 1)
    raise ReportRequestInvalid(texts.MSG_REPORT_PERIOD_INVALID)


def last_n_days(today: date, n: int) -> tuple[date, date]:
    """Last N days = the N days ending today, today included (spec §9.6)."""
    return today - timedelta(days=n - 1), today


def most_frequent_diagnosis(counts: dict[str, int]) -> str | None:
    """Image classification results only; ties go to the more severe class (A7); None without inspections."""
    best = max(counts.values(), default=0)
    if best <= 0:
        return None
    return next(cls for cls in texts.SEVERITY_ORDER if counts.get(cls, 0) == best)


def inspection_counts(db: Session, cfg: AppConfig, source: DataSource, start: date, end: date) -> dict[str, int]:
    """Inspections per class in local dates start..end (Asia/Amman). All five classes, zeros included.
    Only records of the active data source's kind are counted (is_demo, spec §5.7)."""
    tz = cfg.timezone
    lo = to_naive_utc(local_to_utc(start, time(0, 0), tz))
    hi = to_naive_utc(local_to_utc(end + timedelta(days=1), time(0, 0), tz))
    rows = db.scalars(
        select(Inspection.class_name).where(
            Inspection.created_at >= lo, Inspection.created_at < hi, source.inspection_filter()
        )
    )
    c = Counter(rows)
    return {cls: int(c.get(cls, 0)) for cls in texts.CLASS_NAMES}


def build_report(
    db: Session, cfg: AppConfig, source: DataSource, settings: SystemSettings, now_utc: datetime, period: ReportPeriod,
) -> dict[str, Any]:
    start, end = period.start, period.end
    capacity = settings.capacity_kwp
    tariff = cfg.tariffs[settings.tariff_type]
    errors: dict[str, str] = {}

    try:
        source.prepare(db, now_utc)
    except Exception:  # noqa: BLE001 - the sections below report their own failure
        log.exception("Data source preparation failed")
        db.rollback()

    # 1. Energy Production (+ the period loss of section 3, from the same daily values)
    energy = None
    loss_jod = None
    has_energy = False
    try:
        days = source.daily_energy(db, start, end, now_utc)
        if days:
            has_energy = True
            pairs = [(d.expected_kwh_per_kwp * capacity, d.actual_kwh_per_kwp * capacity) for d in days]
            energy = summarise(sum(e for e, _ in pairs), sum(a for _, a in pairs))
            loss_jod = period_loss_jod(pairs, tariff)
    except DataNotAvailable as exc:
        errors["energy"] = str(exc)

    # 2a. Anomaly Detection
    total_cases = None
    average_drop = None
    status = None
    cases = []
    try:
        cases = source.anomaly_cases(db, start, end, now_utc)
        if has_energy:
            total_cases = len(cases)
            average_drop = sum(c.drop_pct for c in cases) / len(cases) if cases else None  # A6: positive
        status = source.period_status(db, start, end, now_utc)
    except DataNotAvailable as exc:
        errors["anomaly"] = str(exc)

    # 2b. Image Classification and 3. diagnosis/recommendation (stored inspections, not demo constants)
    counts = inspection_counts(db, cfg, source, start, end)
    has_inspections = sum(counts.values()) > 0
    diagnosis = most_frequent_diagnosis(counts)

    empty = not has_energy and not has_inspections
    recommendation = None
    if empty:
        status = None  # never a status for a period without data
    else:
        # Session 9: the actions of all cases of the period (energy cases and unresolved inspections), not the
        # most frequent diagnosis alone (approved plan).
        recommendation = period_recommendation(db, cfg, source, start, end, now_utc, cases if has_energy else [])
    return {
        "data_source": source.name,
        "is_demo": source.is_demo,
        "generated_at": iso_utc(now_utc),
        "period": period.as_dict(),
        "settings": {"panel_count": settings.panel_count, "capacity_kwp": capacity, "tariff_type": settings.tariff_type,
                     "tariff_jod_per_kwh": tariff},
        "empty": empty,
        "message": texts.MSG_REPORT_NO_DATA if empty else None,
        "energy_production": {
            "expected_kwh": energy["expected_kwh"] if energy else None,
            "actual_kwh": energy["actual_kwh"] if energy else None,
            "difference_kwh": energy["difference_kwh"] if energy else None,
            "difference_pct": energy["difference_pct"] if energy else None,
            "direction": energy["direction"] if energy else None,
        },
        "analysis_results": {
            "anomaly_detection": {
                "total_detected_cases": total_cases,
                "average_performance_drop_pct": average_drop,
                "system_status": status,
            },
            "image_classification": {"counts": counts if not empty else {c: None for c in texts.CLASS_NAMES}},
        },
        "losses_and_recommendations": {
            "financial_loss_jod": loss_jod,
            "most_frequent_diagnosis": diagnosis,
            "recommendation": recommendation,
        },
        "errors": errors,
        "snapshot_id": None,  # set by generate_report when the report is stored
    }


# --- snapshots (spec §6 report_snapshots, §9.6 Download PDF) ---------------------------------------------------

def purge_expired_snapshots(db: Session, cfg: AppConfig, now_utc: datetime) -> int:
    """Delete snapshots older than report_snapshot_hours. Returns the number deleted."""
    cutoff = to_naive_utc(now_utc) - timedelta(hours=cfg.report_snapshot_hours)
    return db.execute(delete(ReportSnapshot).where(ReportSnapshot.created_at < cutoff)).rowcount or 0


def generate_report(
    db: Session, cfg: AppConfig, source: DataSource, settings: SystemSettings, now_utc: datetime, body: Any,
    user_id: int,
) -> dict[str, Any]:
    """Validate the period, build the report and store it as a snapshot (a report with data only: an empty
    report has nothing to download, spec §9.6)."""
    period = resolve_period(body, local_date(now_utc, cfg.timezone))
    report = build_report(db, cfg, source, settings, now_utc, period)
    purge_expired_snapshots(db, cfg, now_utc)
    if not report["empty"]:
        snapshot_id = str(uuid.uuid4())
        report["snapshot_id"] = snapshot_id
        db.add(ReportSnapshot(id=snapshot_id, user_id=user_id, payload_json=json.dumps(report),
                              created_at=to_naive_utc(now_utc)))
    db.commit()
    return report


def load_snapshot(db: Session, cfg: AppConfig, snapshot_id: str, user_id: int, now_utc: datetime) -> dict[str, Any]:
    """The stored report exactly as it was generated. Expired snapshots are deleted and answer SnapshotExpired."""
    row = db.get(ReportSnapshot, snapshot_id)
    if row is None or row.user_id != user_id:
        raise SnapshotNotFound(texts.MSG_REPORT_NOT_FOUND)
    if ensure_utc(now_utc) - ensure_utc(row.created_at) > timedelta(hours=cfg.report_snapshot_hours):
        db.delete(row)
        db.commit()
        raise SnapshotExpired(texts.MSG_REPORT_EXPIRED)
    return json.loads(row.payload_json)


def pdf_filename(report: dict[str, Any]) -> str:
    """SolarGuard_Report_<from>_<to>.pdf (spec §9.6)."""
    return f"SolarGuard_Report_{report['period']['start']}_{report['period']['end']}.pdf"
