"""Writes the Demo Dataset into the database, every row flagged is_demo (spec §5.7).

* Inspections and alerts are seeded ONCE (first demo start). They are then ordinary stored records:
  a deleted demo alert stays deleted after a restart.
* Energy readings are materialised idempotently for the window [today - history_days, now]:
  only intervals whose end is not later than now are inserted, so today's figures grow through the
  day like a live feed. The (ts_utc, is_demo) unique constraint prevents duplicates after restarts.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core import texts
from app.core.clock import local_date, local_to_utc, to_naive_utc
from app.core.config import AppConfig
from app.core.formatting import fmt_date_short, fmt_one_decimal
from app.db.meta import bump_change_version, get_meta, set_meta
from app.db.models import Alert, EnergyReading, Inspection
from app.demo.dataset import DemoDataset
from app.services.calculations import drop_pct

META_ANCHOR = "demo_anchor_date"
META_SEEDED_VERSION = "demo_seeded_version"
META_DATASET_HASH = "demo_dataset_sha256"


def dataset_fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def get_or_create_anchor(db: Session, cfg: AppConfig, now_utc: datetime) -> date:
    value = get_meta(db, META_ANCHOR)
    if value:
        return date.fromisoformat(value)
    anchor = local_date(now_utc, cfg.timezone)
    set_meta(db, META_ANCHOR, anchor.isoformat())
    return anchor


def seed_demo_records(db: Session, cfg: AppConfig, ds: DemoDataset, now_utc: datetime, user_id: int) -> bool:
    """Seed demo inspections and alerts once. Returns True if anything was written."""
    if get_meta(db, META_SEEDED_VERSION) is not None:
        return False
    tz = cfg.timezone
    anchor = get_or_create_anchor(db, cfg, now_utc)

    for insp in ds.inspections:
        created = local_to_utc(anchor + timedelta(days=insp.day_offset), insp.local_time, tz)
        confidence = ds.classifier_confidence_pct[insp.class_name]
        db.add(Inspection(
            user_id=user_id, class_name=insp.class_name, confidence=confidence,
            created_at=to_naive_utc(created), is_demo=True,
        ))
        if insp.class_name != "Clean":  # D10: every non-Clean analysis has its own alert
            content = texts.INSPECTION_ALERTS[insp.class_name]
            db.add(Alert(
                user_id=user_id, source="image",
                dedupe_key=f"demo:image:{insp.day_offset}:{insp.local_time.strftime('%H%M')}",
                priority=content["priority"], title=content["title"],
                description=content["description"].format(confidence=fmt_one_decimal(confidence)),
                recommendation=content["recommendation"],
                created_at=to_naive_utc(created), is_demo=True,
            ))

    for ea in ds.energy_alerts:
        day = anchor + timedelta(days=ea.day_offset)
        profile_day = ds.day_for_offset(ea.day_offset)
        drop = drop_pct(profile_day.expected_kwh_per_kwp, profile_day.actual_kwh_per_kwp)
        content = texts.ENERGY_ALERTS[ea.priority]
        # A5: an energy alert's creation time is the end of its day (local midnight).
        created = local_to_utc(day + timedelta(days=1), time(0, 0), tz)
        db.add(Alert(
            user_id=user_id, source="energy", dedupe_key=f"demo:energy:{day.isoformat()}",
            priority=ea.priority, title=content["title"],
            description=content["description"].format(drop=fmt_one_decimal(drop or 0.0), date=fmt_date_short(day)),
            recommendation=content["recommendation"],
            created_at=to_naive_utc(created), is_demo=True,
        ))

    set_meta(db, META_SEEDED_VERSION, str(ds.version))
    bump_change_version(db)
    return True


def ensure_demo_energy(db: Session, cfg: AppConfig, ds: DemoDataset, now_utc: datetime) -> int:
    """Insert the missing demo readings up to now. Returns the number of rows inserted."""
    tz = cfg.timezone
    anchor = get_or_create_anchor(db, cfg, now_utc)
    today = local_date(now_utc, tz)
    start = today - timedelta(days=cfg.demo_history_days)

    existing = set(
        db.scalars(
            select(EnergyReading.ts_utc).where(
                EnergyReading.is_demo.is_(True), EnergyReading.local_date >= start, EnergyReading.local_date <= today
            )
        )
    )
    now_naive = to_naive_utc(now_utc)
    inserted = 0
    day = start
    while day <= today:
        index, profile_day = ds.day_for_date(day, anchor)
        for end_hour, fraction in sorted(ds.interval_shape.items()):
            ts = to_naive_utc(local_to_utc(day, time(0, 0), tz) + timedelta(hours=end_hour))
            if ts > now_naive or ts in existing:
                continue
            db.add(EnergyReading(
                ts_utc=ts, local_date=day, source_day=f"demo:{index}",
                expected_kwh_per_kwp=profile_day.expected_kwh_per_kwp * fraction,
                actual_kwh_per_kwp=profile_day.actual_kwh_per_kwp * fraction,
                irradiance=None, temperature=None,  # demo data never invents sensor readings
                is_demo=True,
            ))
            inserted += 1
        day += timedelta(days=1)
    if inserted:
        db.flush()  # autoflush is off: make the new rows visible to a following query in this transaction
        bump_change_version(db)
    return inserted


def rebuild_demo_energy(db: Session, cfg: AppConfig, ds: DemoDataset, now_utc: datetime) -> int:
    """Replace all demo energy readings with values from `ds` (used when demo_dataset.json changed).
    Only rows flagged is_demo are touched; inspections and alerts are not (they are seeded once)."""
    db.execute(delete(EnergyReading).where(EnergyReading.is_demo.is_(True)))
    db.flush()
    inserted = ensure_demo_energy(db, cfg, ds, now_utc)
    bump_change_version(db)
    return inserted


def record_dataset_fingerprint(db: Session, path: Path) -> None:
    set_meta(db, META_DATASET_HASH, dataset_fingerprint(path))
