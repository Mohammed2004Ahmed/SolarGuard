"""Replay of the prepared real energy data as a simulated live feed (spec §5.2.3).

* Mapping: each calendar date D uses one VALID source day: the same day `replay.season_shift_months` later
  in the year (6: Dec -> Jun, Jan -> Jul, Feb -> Aug, so Jordan's winter shows winter production of the
  southern-hemisphere source; 0: the spec's same month and day); the most recent year if several exist; if
  that day is not valid, the nearest valid day around it. The source day is stored on every reading
  (`source_day`, internal traceability; never shown on screen).
* Clock time: an interval that started at 10:05 local time on the source day becomes the interval that starts
  at 10:05 Asia/Amman time on D. `ts_utc` is the END of the interval (as for the demo readings).
* Backfill: every interval from today - backfill_days through now; live growth: every call inserts the
  intervals of today that have ended (the frontend polling calls it every 30 seconds).
* Idempotent: unique (ts_utc, is_demo); a day that is complete is remembered in `meta`.
* Day closing: every closed day gets one daily_results row (paired sums, drop, band) and, with a band, one
  anomaly_cases row. Energy alerts follow in the same transaction (Decision Engine, app.services.decision).

Measured values are never changed or filled: a reading without production has actual = NULL, one without
irradiance has expected = NULL, and daily sums use only intervals where both exist.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import and_, func, insert, select
from sqlalchemy.orm import Session

from app.core import texts
from app.core.clock import local_date, local_to_utc, to_naive_utc
from app.core.config import AppConfig
from app.db.meta import bump_change_version, get_meta, set_meta
from app.db.models import AnomalyCase, DailyResult, EnergyReading
from app.energy_data.estimator import ExpectedEnergyEstimator
from app.engine.status import band_for_drop, check_thresholds, effective_low
from app.services.calculations import drop_pct

log = logging.getLogger(__name__)

META_COMPLETE_THROUGH = "real_replay_complete_through"  # last date whose intervals are all stored
META_CLOSED_THROUGH = "real_days_closed_through"        # last date with a daily result


class PreparedDataMissing(RuntimeError):
    """The prepared file is missing or unusable. The message is shown to the user."""


@dataclass(frozen=True)
class Interval:
    start_minute: int            # minutes after local midnight on the source day
    actual_kwh_per_kwp: float | None
    irradiance_wm2: float | None
    irradiance_source: str
    temperature_c: float | None


@dataclass
class PreparedDataset:
    interval_minutes: int
    days: dict[date, list[Interval]]   # valid days only
    all_days: int

    @property
    def valid_days(self) -> list[date]:
        return sorted(self.days)


def _num(value: str) -> float | None:
    return float(value) if value not in ("", "nan", "NaN") else None


def load_prepared(path: Path, interval_minutes: int) -> PreparedDataset:
    if not path.exists():
        raise PreparedDataMissing(texts.MSG_REAL_DATA_NOT_AVAILABLE)
    days: dict[date, list[Interval]] = {}
    seen: set[date] = set()
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            d = date.fromisoformat(row["local_date"])
            seen.add(d)
            if row["day_valid"] != "1":
                continue
            hh, mm = int(row["ts_local"][11:13]), int(row["ts_local"][14:16])
            days.setdefault(d, []).append(Interval(
                start_minute=hh * 60 + mm,
                actual_kwh_per_kwp=_num(row["actual_kwh_per_kwp"]),
                irradiance_wm2=_num(row["irradiance_wm2"]),
                irradiance_source=row["irradiance_source"],
                temperature_c=_num(row["temperature_c"]),
            ))
    if not days:
        raise PreparedDataMissing("The prepared energy file has no valid days.")
    return PreparedDataset(interval_minutes=interval_minutes, days=days, all_days=len(seen))


def _day_of_year(month: int, day: int) -> int:
    return date(2001, month, day).timetuple().tm_yday  # a non-leap year: 29 February is mapped to 28 first


def seasonal_month_day(target: date, shift_months: int) -> tuple[int, int]:
    """(month, day) of the source day for calendar date `target`.

    shift_months = 6 aligns the seasons of the southern-hemisphere source with Jordan (Dec -> Jun, Jan -> Jul,
    Feb -> Aug, ...); 0 is the spec's same-month-and-day rule. A day that does not exist in the source month
    becomes that month's last day (31 Aug -> 28 Feb, 31 Mar -> 30 Sep; 29 Feb -> 28 Feb with no shift)."""
    month = (target.month - 1 + shift_months) % 12 + 1
    last = (date(2001, month % 12 + 1, 1) - date(2001, month, 1)).days if month != 12 else 31
    return month, min(target.day, last)


def source_day_for(target: date, valid_days: list[date], shift_months: int = 0) -> date:
    """The valid source day used for calendar date `target` (spec §5.2.3 with the seasonal alignment):
    the source day with the mapped month and day (the most recent year if several exist); if that day is not
    valid, the nearest valid day of the year around it."""
    month, day = seasonal_month_day(target, shift_months)
    same = [d for d in valid_days if (d.month, d.day) == (month, day)]
    if same:
        return max(same)
    want = _day_of_year(month, day)

    def distance(d: date) -> tuple[int, int]:
        diff = abs(_day_of_year(d.month, min(d.day, 28) if d.month == 2 else d.day) - want)
        return (min(diff, 365 - diff), -d.toordinal())  # nearest; ties -> the more recent day

    return min(valid_days, key=distance)


class Replay:
    def __init__(self, cfg: AppConfig, dataset: PreparedDataset, estimator: ExpectedEnergyEstimator):
        self.cfg = cfg
        self.dataset = dataset
        self.estimator = estimator
        self.step = timedelta(minutes=dataset.interval_minutes)
        t = cfg.drop_thresholds_pct
        self.low = effective_low(t["low"], estimator.daily_mape)
        self.medium, self.high = t["medium"], t["high"]
        check_thresholds(self.low, self.medium, self.high)
        self.min_expected = float(cfg.raw["min_expected_kwh_per_kwp_for_evaluation"])
        self._valid = dataset.valid_days
        self.shift_months = int(cfg.raw["replay"].get("season_shift_months", 0))
        self._rows_cache: dict[date, list[dict]] = {}

    # --- readings -------------------------------------------------------------------------------
    def _rows_for(self, target: date, cache: bool = True) -> list[dict]:
        """All readings of calendar date `target`, ts_utc ascending. Today's rows are cached (the live feed asks
        for them on every poll); the backfill passes cache=False so hundreds of past days are not kept."""
        cached = self._rows_cache.get(target)
        if cached is not None:
            return cached
        src = source_day_for(target, self._valid, self.shift_months)
        hours = self.dataset.interval_minutes / 60.0
        tz = self.cfg.timezone
        midnight = local_to_utc(target, time(0, 0), tz)
        rows = []
        intervals = self.dataset.days[src]
        expected_values = self.estimator.expected_for_day(intervals, src, hours)  # features of the SOURCE day
        for iv, expected in zip(intervals, expected_values):
            rows.append({
                "ts_utc": to_naive_utc(midnight + timedelta(minutes=iv.start_minute) + self.step),
                "local_date": target,
                "source_day": src.isoformat(),
                "expected_kwh_per_kwp": expected,
                "actual_kwh_per_kwp": iv.actual_kwh_per_kwp,
                "irradiance": iv.irradiance_wm2,
                "temperature": iv.temperature_c,
                "is_demo": False,
            })
        if cache:
            self._rows_cache.clear()  # only the current day is kept
            self._rows_cache[target] = rows
        return rows

    def ensure_readings(self, db: Session, now_utc: datetime) -> int:
        """Insert the missing readings from today - backfill_days through now. Returns rows inserted."""
        tz = self.cfg.timezone
        today = local_date(now_utc, tz)
        first = today - timedelta(days=int(self.cfg.raw["replay"]["backfill_days"]))
        done = get_meta(db, META_COMPLETE_THROUGH)
        start = max(first, date.fromisoformat(done) + timedelta(days=1)) if done else first
        if start > today:
            return 0
        now_naive = to_naive_utc(now_utc)
        existing = set(db.scalars(select(EnergyReading.ts_utc).where(
            EnergyReading.is_demo.is_(False), EnergyReading.local_date >= start, EnergyReading.local_date <= today)))
        inserted = 0
        batch: list[dict] = []
        day = start
        while day <= today:
            for row in self._rows_for(day, cache=(day == today)):
                if row["ts_utc"] <= now_naive and row["ts_utc"] not in existing:
                    batch.append(row)
            if len(batch) >= 20000:
                db.execute(insert(EnergyReading), batch)
                inserted += len(batch)
                batch = []
            day += timedelta(days=1)
        if batch:
            db.execute(insert(EnergyReading), batch)
            inserted += len(batch)
        # Every day before today is complete now (its last interval ended at local midnight <= now).
        if today - timedelta(days=1) >= start:
            set_meta(db, META_COMPLETE_THROUGH, (today - timedelta(days=1)).isoformat())
        if inserted:
            db.flush()
            bump_change_version(db)
            log.info("Real energy replay: %d readings inserted", inserted)
        return inserted

    # --- day closing ----------------------------------------------------------------------------
    def close_days(self, db: Session, now_utc: datetime, first: date | None = None) -> int:
        """One daily result (and a case when banded) for every closed day without one. Returns days closed.
        `first`: the earliest day to close (default: today - backfill_days; the recalculation passes the first
        stored day)."""
        tz = self.cfg.timezone
        today = local_date(now_utc, tz)
        yesterday = today - timedelta(days=1)
        if first is None:
            first = today - timedelta(days=int(self.cfg.raw["replay"]["backfill_days"]))
        closed = get_meta(db, META_CLOSED_THROUGH)
        start = max(first, date.fromisoformat(closed) + timedelta(days=1)) if closed else first
        if start > yesterday:
            return 0
        both = and_(EnergyReading.expected_kwh_per_kwp.is_not(None), EnergyReading.actual_kwh_per_kwp.is_not(None))
        sums = {
            r[0]: (float(r[1] or 0.0), float(r[2] or 0.0))
            for r in db.execute(
                select(EnergyReading.local_date, func.sum(EnergyReading.expected_kwh_per_kwp),
                       func.sum(EnergyReading.actual_kwh_per_kwp))
                .where(EnergyReading.is_demo.is_(False), both,
                       EnergyReading.local_date >= start, EnergyReading.local_date <= yesterday)
                .group_by(EnergyReading.local_date))
        }
        have_result = set(db.scalars(select(DailyResult.date).where(
            DailyResult.is_demo.is_(False), DailyResult.date >= start, DailyResult.date <= yesterday)))
        have_case = set(db.scalars(select(AnomalyCase.date).where(
            AnomalyCase.is_demo.is_(False), AnomalyCase.date >= start, AnomalyCase.date <= yesterday)))
        # Session 14: the inspected panel's condition lowers that day's expected energy (the same factor the screens
        # use, app.services.panel_condition); actual energy and the stored readings stay as they are.
        from app.services.panel_condition import load_timeline, user_analyses

        timeline = load_timeline(db, user_analyses())
        count = 0
        day = start
        while day <= yesterday:
            if day not in have_result and day in sums:
                expected, actual = sums[day]
                expected *= timeline.factor(day)
                drop = drop_pct(expected, actual) if expected >= self.min_expected else None
                band = band_for_drop(drop, self.low, self.medium, self.high)
                db.add(DailyResult(date=day, expected_kwh_per_kwp=expected, actual_kwh_per_kwp=actual,
                                   drop_pct=drop, band=band, is_demo=False))
                if band is not None and day not in have_case:
                    db.add(AnomalyCase(date=day, drop_pct=drop, band=band, is_demo=False))
                count += 1
            day += timedelta(days=1)
        set_meta(db, META_CLOSED_THROUGH, yesterday.isoformat())
        if count:
            db.flush()
            bump_change_version(db)
        return count
