"""Decision Engine service layer (Session 9): gathers the evidence from the database, calls the pure engine
functions (app.engine) and stores energy alerts.

* Energy alerts: one per case day, only for days within alert_backfill_days of today, created once when the day
  has closed (meta energy_alerts_through), with the unique key energy:<date>. Insert only: an existing alert is
  never changed, and a deleted one is not created again. Created in the transaction that stores the case.
* An alert's diagnosis uses the latest inspection up to the end of its own day, so it describes that day only.
* Reports: the recommendation combines the actions of every case of the period: each energy case (its own
  diagnosis) and each non-Clean inspection not followed by a later Clean inspection in the period.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import texts
from app.core.clock import local_date, local_to_utc, to_naive_utc
from app.core.config import AppConfig
from app.db.meta import bump_change_version, get_meta, set_meta
from app.db.models import Alert, Inspection, User
from app.engine.alerts import alert_for_energy_case
from app.engine.causes import DiagnosisRules
from app.engine.diagnosis import Diagnosis, InspectionFact, combine_actions, diagnose_day
from app.energy_data.replay import META_CLOSED_THROUGH as META_DAYS_CLOSED_THROUGH
from app.services.data_source import CaseRecord, DataNotAvailable, DataSource

log = logging.getLogger(__name__)

META_ENERGY_ALERTS_THROUGH = "energy_alerts_through"  # last date whose energy alert (if any) was created


def rules_for(cfg: AppConfig, source: DataSource) -> DiagnosisRules:
    d = cfg.diagnosis
    try:
        limits = source.estimator_limits()
    except DataNotAvailable:
        limits = None
    return DiagnosisRules(
        inspection_context_days=int(d["inspection_context_days"]),
        min_stopped_minutes=int(d["min_stopped_minutes"]),
        high_temperature_c=float(d["high_temperature_c"]),
        low_sunlight_ratio=float(d["low_sunlight_ratio"]),
        monthly_bias_min_days=int(d["monthly_bias_min_days"]),
        monthly_bias_min_pct=float(d["monthly_bias_min_pct"]),
        backup_sensor_min_share=float(d["backup_sensor_min_share"]),
        estimator=limits,
    )


def latest_inspection(db: Session, cfg: AppConfig, source: DataSource, day: date,
                      context_days: int) -> InspectionFact | None:
    """The source's latest inspection in the context_days before the end of `day` (local midnight)."""
    tz = cfg.timezone
    end = local_to_utc(day + timedelta(days=1), time(0, 0), tz)
    row = db.execute(
        select(Inspection.class_name, Inspection.created_at)
        .where(source.inspection_filter(), Inspection.created_at >= to_naive_utc(end - timedelta(days=context_days)),
               Inspection.created_at < to_naive_utc(end))
        .order_by(Inspection.created_at.desc(), Inspection.id.desc())
        .limit(1)
    ).first()
    return InspectionFact(row[0], local_date(row[1], tz)) if row else None


def diagnose_case(db: Session, cfg: AppConfig, source: DataSource, case: CaseRecord, rules: DiagnosisRules,
                  cache: dict[str, Any] | None = None) -> Diagnosis:
    evidence = source.case_evidence(db, case, cache if cache is not None else {})
    return diagnose_day(evidence, latest_inspection(db, cfg, source, case.day, rules.inspection_context_days), rules)


def create_energy_alerts(db: Session, cfg: AppConfig, source: DataSource, now_utc: datetime) -> int:
    """Energy alerts for the closed case days within alert_backfill_days of today that have none yet. Returns the
    number created. Real data only: the Demo Dataset brings its own demo alerts."""
    if source.is_demo:
        return 0
    tz = cfg.timezone
    today = local_date(now_utc, tz)
    closed = get_meta(db, META_DAYS_CLOSED_THROUGH)
    if closed is None:
        return 0
    end = min(today - timedelta(days=1), date.fromisoformat(closed))
    first = today - timedelta(days=cfg.alert_backfill_days)
    done = get_meta(db, META_ENERGY_ALERTS_THROUGH)
    start = max(first, date.fromisoformat(done) + timedelta(days=1)) if done else first
    if start > end:
        return 0
    user_id = db.scalar(select(func.min(User.id)))
    if user_id is None:
        return 0
    cases = source.anomaly_cases(db, start, end, now_utc)
    keys = {c.day: f"energy:{c.day.isoformat()}" for c in cases}
    existing = set(db.scalars(select(Alert.dedupe_key).where(Alert.dedupe_key.in_(list(keys.values()))))) if keys else set()
    rules = rules_for(cfg, source)
    cache: dict[str, Any] = {}
    created = 0
    for case in cases:
        if keys[case.day] in existing:
            continue
        content = alert_for_energy_case(diagnose_case(db, cfg, source, case, rules, cache))
        db.add(Alert(
            user_id=user_id, source=content.source, dedupe_key=keys[case.day], priority=content.priority,
            title=content.title, description=content.description, recommendation=content.recommendation,
            # A5: an energy alert's creation time is the end of its day (local midnight)
            created_at=to_naive_utc(local_to_utc(case.day + timedelta(days=1), time(0, 0), tz)), is_demo=False,
        ))
        created += 1
    set_meta(db, META_ENERGY_ALERTS_THROUGH, end.isoformat())
    if created:
        db.flush()
        bump_change_version(db)
        log.info("Decision Engine: %d energy alert(s) created", created)
    return created


def unresolved_inspection_classes(db: Session, cfg: AppConfig, source: DataSource, start: date, end: date,
                                  now_utc: datetime) -> list[str]:
    """Non-Clean inspections of local dates start..end (up to now) that no later Clean inspection of the period
    follows (a later Clean result shows the condition was resolved, e.g. after cleaning)."""
    tz = cfg.timezone
    lo = to_naive_utc(local_to_utc(start, time(0, 0), tz))
    hi = min(to_naive_utc(local_to_utc(end + timedelta(days=1), time(0, 0), tz)),
             to_naive_utc(now_utc) + timedelta(microseconds=1))
    rows = list(db.scalars(select(Inspection.class_name).where(
        source.inspection_filter(), Inspection.created_at >= lo, Inspection.created_at < hi)
        .order_by(Inspection.created_at, Inspection.id)))
    last_clean = max((i for i, c in enumerate(rows) if c == "Clean"), default=-1)
    return [c for c in rows[last_clean + 1:] if c != "Clean"]


def period_actions(db: Session, cfg: AppConfig, source: DataSource, start: date, end: date, now_utc: datetime,
                   cases: Iterable[CaseRecord]) -> list[str]:
    rules = rules_for(cfg, source)
    cache: dict[str, Any] = {}
    actions: list[str] = []
    for case in cases:
        actions.extend(diagnose_case(db, cfg, source, case, rules, cache).actions)
    actions.extend(texts.CLASS_ACTIONS[c] for c in unresolved_inspection_classes(db, cfg, source, start, end, now_utc))
    return actions


def period_recommendation(db: Session, cfg: AppConfig, source: DataSource, start: date, end: date,
                          now_utc: datetime, cases: Iterable[CaseRecord]) -> str:
    """One text combining the actions of all cases of the period; "No action required." without cases."""
    return combine_actions(period_actions(db, cfg, source, start, end, now_utc, cases))
