"""Recalculate the stored expected energy with the configured estimator (Session 10).

    python -m app.energy_data.recompute            # dry run: shows exactly which records would be recalculated
    python -m app.energy_data.recompute --apply    # backup, verified restore test, recalculation, checks

What is recalculated (real data only, is_demo = 0):
* energy_readings.expected_kwh_per_kwp  - the derived column only, from the same source day and measured inputs;
* daily_results and anomaly_cases       - derived from the readings, rebuilt for every stored day;
* meta: real_days_closed_through, expected_energy_estimator, change_version.
Never changed (checked by fingerprints before and after): every other column of energy_readings (actual
production, irradiance, temperature, timestamps, source day), every demo row, inspections, alerts, users, system
settings, report snapshots. Existing alerts stay exactly as they are; no alert is created for past days
(energy_alerts_through is kept).

Safety: before anything is written, the database is copied with SQLite's backup API to
backend/data/backups/solarguard_before_recompute_<UTC time>.db; the copy must pass PRAGMA integrity_check and have
the same fingerprints as the database; it is then restored into a temporary file the same way (a restore test),
which must pass the same checks. The recalculation runs in one transaction: any failure leaves the database as it
was. To undo it, stop the backend and copy the backup file over backend/data/solarguard.db.
"""

from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
import tempfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import bindparam, delete, select

PROTECTED_QUERIES = {
    "energy_readings (measured columns)": "select id, ts_utc, local_date, source_day, actual_kwh_per_kwp, irradiance, "
                                          "temperature, is_demo from energy_readings where id <= :maxid order by id",
    "energy_readings (demo rows, all columns)": "select * from energy_readings where is_demo = 1 and id <= :maxid "
                                                "order by id",
    "daily_results (demo rows)": "select * from daily_results where is_demo = 1 order by id",
    "anomaly_cases (demo rows)": "select * from anomaly_cases where is_demo = 1 order by id",
    "inspections": "select * from inspections order by id",
    "alerts": "select * from alerts order by id",
    "users": "select * from users order by id",
    "system_settings": "select * from system_settings order by user_id",
    "report_snapshots": "select * from report_snapshots order by id",
}
ALL_DATA_QUERIES = {**PROTECTED_QUERIES,
                    "energy_readings (expected)": "select id, expected_kwh_per_kwp from energy_readings order by id",
                    "daily_results": "select * from daily_results order by id",
                    "anomaly_cases": "select * from anomaly_cases order by id",
                    "meta": "select * from meta order by key"}

META_ESTIMATOR = "expected_energy_estimator"


def fingerprints(path: Path, queries: dict[str, str], maxid: int | None = None) -> dict[str, str]:
    """Row count and hash of each query. Readings are compared up to `maxid` (the last reading when the run
    started), so a reading a running backend adds meanwhile is not mistaken for a change."""
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        if maxid is None:
            maxid = con.execute("select coalesce(max(id), 0) from energy_readings").fetchone()[0]
        out = {}
        for name, q in queries.items():
            h = hashlib.sha256()
            n = 0
            for row in con.execute(q, {"maxid": maxid} if ":maxid" in q else {}):
                h.update(repr(row).encode())
                n += 1
            out[name] = f"{n} rows, sha256 {h.hexdigest()[:16]}"
        return out
    finally:
        con.close()


def integrity_ok(path: Path) -> bool:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        return con.execute("pragma integrity_check").fetchone()[0] == "ok"
    finally:
        con.close()


def sqlite_copy(src: Path, dst: Path) -> None:
    s = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def backup_and_verify(db: Path, backup_dir: Path, prefix: str = "solarguard_before_recompute") -> Path:
    """Backup + restore test. Raises RuntimeError if anything does not match."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = backup_dir / f"{prefix}_{stamp}.db"
    sqlite_copy(db, backup)
    live = fingerprints(db, ALL_DATA_QUERIES)
    if not integrity_ok(backup) or fingerprints(backup, ALL_DATA_QUERIES) != live:
        raise RuntimeError(f"The backup {backup} does not match the database; nothing was changed.")
    with tempfile.TemporaryDirectory() as tmp:
        restored = Path(tmp) / "restore_test.db"
        sqlite_copy(backup, restored)
        if not integrity_ok(restored) or fingerprints(restored, ALL_DATA_QUERIES) != live:
            raise RuntimeError("The restore test of the backup failed; nothing was changed.")
    return backup


def plan(db: Path) -> dict[str, int]:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        q = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "real readings (expected value recalculated)": q("select count(*) from energy_readings where is_demo = 0"),
            "  of which with irradiance (daylight or night)": q(
                "select count(*) from energy_readings where is_demo = 0 and irradiance is not null"),
            "real days": q("select count(distinct local_date) from energy_readings where is_demo = 0"),
            "real daily_results (rebuilt)": q("select count(*) from daily_results where is_demo = 0"),
            "real anomaly_cases (rebuilt)": q("select count(*) from anomaly_cases where is_demo = 0"),
            "alerts (unchanged)": q("select count(*) from alerts"),
            "inspections (unchanged)": q("select count(*) from inspections"),
            "demo readings (unchanged)": q("select count(*) from energy_readings where is_demo = 1"),
        }
    finally:
        con.close()


def stored_estimator_id(db_session, cfg) -> str | None:
    """The estimator of the stored expected values: the meta key, or, for a database from before Session 10 that
    has real readings, the interim baseline (the only estimator that existed)."""
    from app.db.meta import get_meta
    from app.db.models import EnergyReading
    from app.energy_data.estimator import EstimatorNotAvailable, IrradianceBaselineEstimator

    stored = get_meta(db_session, META_ESTIMATOR)
    if stored:
        return stored
    has_real = db_session.scalar(select(EnergyReading.id).where(EnergyReading.is_demo.is_(False)).limit(1))
    if has_real is None:
        return None
    try:
        return IrradianceBaselineEstimator.from_file(cfg.path("energy_baseline")).id
    except EstimatorNotAvailable:
        return "irradiance_baseline:unknown"


def recalculate(db_session, cfg, replay, now_utc: datetime) -> dict[str, object]:
    """Recalculate inside the caller's transaction. Returns a summary."""
    from app.db.meta import bump_change_version, set_meta
    from app.db.models import AnomalyCase, DailyResult, EnergyReading, Meta
    from app.energy_data.replay import META_CLOSED_THROUGH

    days = list(db_session.scalars(select(EnergyReading.local_date).where(EnergyReading.is_demo.is_(False))
                                   .distinct().order_by(EnergyReading.local_date)))
    before = Counter(db_session.scalars(select(AnomalyCase.band).where(AnomalyCase.is_demo.is_(False))))
    table = EnergyReading.__table__
    stmt = table.update().where(table.c.id == bindparam("rid")).values(expected_kwh_per_kwp=bindparam("e"))
    updated = 0
    for day in days:
        stored = db_session.execute(select(EnergyReading.id, EnergyReading.ts_utc, EnergyReading.source_day)
                                    .where(EnergyReading.is_demo.is_(False), EnergyReading.local_date == day)).all()
        fresh = {r["ts_utc"]: r for r in replay._rows_for(day, cache=False)}
        params = []
        for rid, ts, src in stored:
            row = fresh.get(ts)
            if row is None or row["source_day"] != src:
                raise RuntimeError(f"Reading {rid} ({ts}) does not match the prepared data; nothing was changed.")
            params.append({"rid": rid, "e": row["expected_kwh_per_kwp"]})
        if params:
            db_session.connection().execute(stmt, params)  # Core executemany: only this column
            updated += len(params)
    db_session.execute(delete(AnomalyCase).where(AnomalyCase.is_demo.is_(False)))
    db_session.execute(delete(DailyResult).where(DailyResult.is_demo.is_(False)))
    db_session.execute(delete(Meta).where(Meta.key == META_CLOSED_THROUGH))
    closed = replay.close_days(db_session, now_utc, first=days[0]) if days else 0
    set_meta(db_session, META_ESTIMATOR, replay.estimator.id)
    bump_change_version(db_session)
    after = Counter(db_session.scalars(select(AnomalyCase.band).where(AnomalyCase.is_demo.is_(False))))
    return {"readings_updated": updated, "days": len(days), "days_closed": closed,
            "cases_before": dict(before), "cases_after": dict(after), "estimator": replay.estimator.id,
            "effective_low_pct": replay.low}


def main(argv: list[str] | None = None) -> int:
    from app.core.config import load_config
    from app.db.base import make_engine, make_session_factory
    from app.energy_data.estimator import make_estimator
    from app.energy_data.replay import Replay, load_prepared

    ap = argparse.ArgumentParser(description="Recalculate stored expected energy with the configured estimator.")
    ap.add_argument("--apply", action="store_true", help="back up, then recalculate (default: dry run)")
    ap.add_argument("--db", type=Path, help="database file (default: paths.database)")
    ap.add_argument("--config", type=Path, help="config file (default: config/config.yaml)")
    args = ap.parse_args(argv)
    cfg = load_config(args.config) if args.config else load_config()
    db = (args.db or cfg.path("database")).resolve()
    if not db.exists():
        print(f"Database not found: {db}")
        return 1
    estimator = make_estimator(cfg)
    replay = Replay(cfg, load_prepared(cfg.path("energy_prepared"), int(cfg.raw["energy_data"]["interval_minutes"])),
                    estimator)
    session_factory = make_session_factory(make_engine(db))
    with session_factory() as s:
        current = stored_estimator_id(s, cfg)
    print(f"database: {db}")
    print(f"stored expected values from: {current}")
    print(f"configured estimator:        {estimator.id} (lowest drop band {replay.low:.2f}%)")
    print("records:")
    for k, v in plan(db).items():
        print(f"  {k}: {v}")
    if not args.apply:
        print("dry run: nothing was changed. Add --apply to back up and recalculate.")
        return 0

    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    maxid = con.execute("select coalesce(max(id), 0) from energy_readings").fetchone()[0]
    con.close()
    protected_before = fingerprints(db, PROTECTED_QUERIES, maxid)
    backup = backup_and_verify(db, db.parent / "backups")
    print(f"backup: {backup} (integrity ok, identical to the database, restore test passed)")
    with session_factory() as s:
        try:
            summary = recalculate(s, cfg, replay, datetime.now(timezone.utc))
            s.commit()
        except Exception:
            s.rollback()
            raise
    protected_after = fingerprints(db, PROTECTED_QUERIES, maxid)
    changed = [k for k in protected_before if protected_before[k] != protected_after[k]]
    for k, v in summary.items():
        print(f"  {k}: {v}")
    if changed:
        print(f"WARNING: protected data changed: {changed}. Restore the backup: {backup}")
        return 2
    print("protected data unchanged: " + "; ".join(f"{k} {v}" for k, v in protected_after.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
