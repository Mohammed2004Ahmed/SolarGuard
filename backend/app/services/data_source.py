"""The data_source switch (spec §5.7 guarantee 3, D13).

Every screen-facing service asks a DataSource; nothing else knows whether data is demo or real.
Both implementations return per-kWp values with the same shapes; the services multiply by the
current capacity, so panel count and tariff changes rescale demo and real data alike.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
import statistics
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from app.core import texts
from app.core.clock import local_date, local_to_utc, to_naive_utc
from app.core.config import AppConfig
from app.db.models import Alert, AnomalyCase, DailyResult, EnergyReading, Inspection
from app.engine.causes import DayEvidence, EstimatorLimits, MonthlyBias, backup_sensor_max_apparent_drop
from app.engine.status import band_for_drop, effective_low, image_status, overall_status, status_for_band
from app.services.calculations import drop_pct
from app.db.meta import get_meta, set_meta
from app.demo.dataset import DemoDataset, DemoDatasetError, load_demo_dataset
from app.demo.seed import (
    META_DATASET_HASH,
    dataset_fingerprint,
    ensure_demo_energy,
    get_or_create_anchor,
    rebuild_demo_energy,
    record_dataset_fingerprint,
)

log = logging.getLogger(__name__)


class DataNotAvailable(Exception):
    """The selected data source cannot provide this value (yet). The message is user-facing."""


@dataclass(frozen=True)
class DailyEnergy:
    day: date
    expected_kwh_per_kwp: float
    actual_kwh_per_kwp: float


@dataclass(frozen=True)
class CaseRecord:
    day: date
    drop_pct: float
    band: str


@dataclass(frozen=True)
class AlertRecord:
    id: str
    source: str
    priority: str
    title: str
    description: str
    recommendation: str
    created_at: datetime
    is_demo: bool


def _alert_record(row: Alert) -> AlertRecord:
    return AlertRecord(
        id=row.id, source=row.source, priority=row.priority, title=row.title, description=row.description,
        recommendation=row.recommendation, created_at=row.created_at, is_demo=row.is_demo,
    )


class DataSource(ABC):
    name: str
    is_demo: bool

    @abstractmethod
    def prepare(self, db: Session, now_utc: datetime) -> None:
        """Bring stored data up to date before reading (demo: materialise readings up to now)."""

    @abstractmethod
    def _stored_daily_energy(self, db: Session, start: date, end: date, now_utc: datetime) -> list[DailyEnergy]:
        """Per-day sums of the STORED per-kWp values for local dates start..end (inclusive), readings up to now."""

    def daily_energy(self, db: Session, start: date, end: date, now_utc: datetime) -> list[DailyEnergy]:
        """Per-day sums of per-kWp values for local dates start..end (inclusive), readings up to now. Expected energy
        includes the panels' conditions (Session 14; per panel since Session 16, app.services.panel_condition); actual
        energy is the stored value, never changed."""
        from app.services.panel_condition import load_timeline

        rows = self._stored_daily_energy(db, start, end, now_utc)
        timeline = load_timeline(db, self.inspection_filter())
        if not timeline.changes:
            return rows
        return [DailyEnergy(day=r.day, expected_kwh_per_kwp=r.expected_kwh_per_kwp * timeline.factor(r.day),
                            actual_kwh_per_kwp=r.actual_kwh_per_kwp) for r in rows]

    @abstractmethod
    def system_status(self, db: Session, now_utc: datetime) -> str:
        """Overall status for the Dashboard: the shared status functions over the last 24 hours (spec §5.6, D8)."""

    @abstractmethod
    def energy_status_last_7_days(self, db: Session, now_utc: datetime) -> str:
        """Energy Monitoring banner status: the highest band of the 7 closed days (spec §5.6)."""

    @abstractmethod
    def anomaly_cases(self, db: Session, start: date, end: date, now_utc: datetime) -> list[CaseRecord]:
        """Case days (closed days only, D7) in local dates start..end, oldest first."""

    @abstractmethod
    def period_status(self, db: Session, start: date, end: date, now_utc: datetime) -> str:
        """System Status of a report period, local dates start..end (spec §5.6, D8): the worse of the energy
        status (highest band among the closed days of the period) and the image status (worst inspection of the
        period, up to now)."""

    @abstractmethod
    def latest_alert(self, db: Session) -> AlertRecord | None:
        """The alert with the newest creation time, or None."""

    @abstractmethod
    def list_alerts(self, db: Session) -> list[AlertRecord]:
        """Stored alerts, newest first (spec §9.5)."""

    def inspection_filter(self):
        """Which stored inspections belong to this source (Reports counts, statuses). Demo: the Demo Dataset
        records and the analyses flagged is_demo (spec §5.7)."""
        return Inspection.is_demo.is_(True)

    def case_evidence(self, db: Session, case: CaseRecord, cache: dict[str, Any]) -> DayEvidence:
        """What the stored data says about one case day (Decision Engine, Session 9). Default: only the drop and
        its band are known (demo data has no interval measurements, so nothing more is claimed)."""
        return DayEvidence(day=case.day, drop_pct=case.drop_pct, band=case.band)

    def estimator_limits(self) -> EstimatorLimits | None:
        """Known limitations of the expected-energy estimate; None when expected energy is not estimated."""
        return None


class DemoDataSource(DataSource):
    name = "demo"
    is_demo = True

    def __init__(self, cfg: AppConfig, dataset: DemoDataset, dataset_path: Path | None = None):
        self.cfg = cfg
        self.dataset = dataset
        self.dataset_path = dataset_path
        self._bad_fingerprint: str | None = None

    def _sync_dataset(self, db: Session, now_utc: datetime) -> bool:
        """If demo_dataset.json changed since its values were stored, reload it and rebuild the demo
        energy readings, so an edited value shows on screen (spec §16.2 Session 3). Returns True if rebuilt."""
        if self.dataset_path is None or not self.dataset_path.exists():
            return False
        current = dataset_fingerprint(self.dataset_path)
        stored = get_meta(db, META_DATASET_HASH)
        if stored is None:  # first start: the stored rows were built from the loaded dataset
            record_dataset_fingerprint(db, self.dataset_path)
            return False
        if current == stored or current == self._bad_fingerprint:
            return False
        try:
            fresh = load_demo_dataset(self.dataset_path)
        except DemoDatasetError as exc:
            self._bad_fingerprint = current  # log once per bad version; keep serving the last good values
            log.error("Demo Dataset changed but is invalid; keeping the previous values: %s", exc)
            return False
        self.dataset = fresh
        self._bad_fingerprint = None
        rebuild_demo_energy(db, self.cfg, fresh, now_utc)
        record_dataset_fingerprint(db, self.dataset_path)
        log.info("Demo Dataset changed: demo energy readings rebuilt")
        return True

    def prepare(self, db: Session, now_utc: datetime) -> None:
        # Always commit: set_meta flushes new rows, so db.new cannot tell whether anything was written.
        self._sync_dataset(db, now_utc)
        ensure_demo_energy(db, self.cfg, self.dataset, now_utc)
        db.commit()

    def _stored_daily_energy(self, db: Session, start: date, end: date, now_utc: datetime) -> list[DailyEnergy]:
        rows = db.execute(
            select(
                EnergyReading.local_date,
                func.coalesce(func.sum(EnergyReading.expected_kwh_per_kwp), 0.0),
                func.coalesce(func.sum(EnergyReading.actual_kwh_per_kwp), 0.0),
            )
            .where(
                EnergyReading.is_demo.is_(True),
                EnergyReading.local_date >= start,
                EnergyReading.local_date <= end,
                EnergyReading.ts_utc <= to_naive_utc(now_utc),
            )
            .group_by(EnergyReading.local_date)
            .order_by(EnergyReading.local_date)
        ).all()
        return [DailyEnergy(day=r[0], expected_kwh_per_kwp=float(r[1]), actual_kwh_per_kwp=float(r[2])) for r in rows]

    def system_status(self, db: Session, now_utc: datetime) -> str:
        """Shared status functions (Session 9 replaces the Demo Dataset value, spec U1): the drop of the demo
        readings of the last 24 hours and the worst demo inspection of the last 24 hours."""
        t = self.cfg.drop_thresholds_pct
        return _status_last_24_hours(db, self, now_utc, effective_low(t["low"], None), t["medium"], t["high"],
                                     float(self.cfg.raw["min_expected_kwh_per_kwp_for_evaluation"]))

    def energy_status_last_7_days(self, db: Session, now_utc: datetime) -> str:
        """Highest band among the 7 closed days (Session 9 replaces the Demo Dataset value, C30)."""
        from app.engine.status import energy_status

        today = local_date(now_utc, self.cfg.timezone)
        return energy_status(c.band for c in self.anomaly_cases(db, today - timedelta(days=7),
                                                                today - timedelta(days=1), now_utc))

    def anomaly_cases(self, db: Session, start: date, end: date, now_utc: datetime) -> list[CaseRecord]:
        # Case days come from the Demo Dataset (anomaly_cases); the drop is computed from the same daily
        # values the screens use, so Reports cannot contradict Energy Monitoring. Today is never a case.
        anchor = get_or_create_anchor(db, self.cfg, now_utc)
        last_closed = local_date(now_utc, self.cfg.timezone) - timedelta(days=1)
        bands = {c.day_offset: c.band for c in self.dataset.anomaly_cases}
        out: list[CaseRecord] = []
        # Only days that have demo readings (history_days before today) can be case days.
        day = max(start, local_date(now_utc, self.cfg.timezone) - timedelta(days=self.cfg.demo_history_days))
        while day <= min(end, last_closed):
            _, profile = self.dataset.day_for_date(day, anchor)
            band = bands.get(profile.day_offset)
            if band is not None:
                out.append(CaseRecord(day, drop_pct(profile.expected_kwh_per_kwp, profile.actual_kwh_per_kwp) or 0.0, band))
            day += timedelta(days=1)
        return out

    def period_status(self, db: Session, start: date, end: date, now_utc: datetime) -> str:
        """Shared status functions on the demo case days and demo inspections of the period (Session 9 replaces
        the Demo Dataset value of the default period, U1)."""
        from app.engine.status import energy_status

        energy = energy_status(c.band for c in self.anomaly_cases(db, start, end, now_utc))
        return overall_status(energy, image_status(_classes_in_period(db, self.cfg, self, start, end, now_utc)))

    def latest_alert(self, db: Session) -> AlertRecord | None:
        alerts = self.list_alerts(db, limit=1)
        return alerts[0] if alerts else None

    def list_alerts(self, db: Session, limit: int | None = None) -> list[AlertRecord]:
        # Newest first; equal creation times keep a stable order by row order of insertion (rowid).
        query = select(Alert).where(Alert.is_demo.is_(True), Alert.resolved_at.is_(None)).order_by(Alert.created_at.desc(), text("alerts.rowid DESC"))
        if limit is not None:
            query = query.limit(limit)
        return [_alert_record(row) for row in db.scalars(query)]


class RealDataSource(DataSource):
    """Real energy data: the replay of the prepared Yulara_2025.csv (spec §5.2.3, Session 7).

    Energy values, daily results, drop bands and statuses come from stored real readings (is_demo = False).
    Inspections and alerts are the user's own records: everything except the Demo Dataset seed (the image
    classifier itself stays a demonstration until the trained model, which its is_demo flag records).
    Energy alerts, causes and recommendations come from the Decision Engine (Session 9, app.services.decision)."""

    name = "real"
    is_demo = False

    def __init__(self, cfg: AppConfig):
        from app.energy_data.estimator import EstimatorNotAvailable, make_estimator
        from app.energy_data.replay import PreparedDataMissing, Replay, load_prepared
        from app.engine.status import ThresholdError

        self.cfg = cfg
        self.replay = None
        self.unavailable: str | None = None
        self._mismatch_logged = False
        try:
            estimator = make_estimator(cfg)
            dataset = load_prepared(cfg.path("energy_prepared"), int(cfg.raw["energy_data"]["interval_minutes"]))
            self.replay = Replay(cfg, dataset, estimator)
        except (EstimatorNotAvailable, PreparedDataMissing) as exc:
            self.unavailable = str(exc)
            log.error("Real data source not available: %s", exc)
        except ThresholdError:
            raise  # spec §5.4: fail startup with a clear message

    def _require(self):
        if self.replay is None:
            raise DataNotAvailable(self.unavailable or texts.MSG_REAL_DATA_NOT_AVAILABLE)
        return self.replay

    def prepare(self, db: Session, now_utc: datetime) -> None:
        if self.replay is None:
            return None
        from app.energy_data.recompute import META_ESTIMATOR, stored_estimator_id
        from app.services.decision import create_energy_alerts

        # Session 10: stored expected values and new ones must come from the same estimator. A different stored
        # estimator means `python -m app.energy_data.recompute --apply` has not run yet: show the stored data and
        # write nothing until then (no mixed history).
        stored = stored_estimator_id(db, self.cfg)
        if stored is None:
            set_meta(db, META_ESTIMATOR, self.replay.estimator.id)
        elif stored != self.replay.estimator.id:
            if not self._mismatch_logged:
                log.warning("Stored expected energy comes from %s, the configured estimator is %s: no new readings "
                            "are added until `python -m app.energy_data.recompute --apply` runs.", stored,
                            self.replay.estimator.id)
                self._mismatch_logged = True
            return None
        elif get_meta(db, META_ESTIMATOR) is None:
            set_meta(db, META_ESTIMATOR, stored)
        self.replay.ensure_readings(db, now_utc)
        self.replay.close_days(db, now_utc)
        create_energy_alerts(db, self.cfg, self, now_utc)  # same transaction: no alert without its case
        db.commit()

    @staticmethod
    def _paired():
        # Only intervals where both values exist: a gap in one never biases the comparison (no filling).
        return and_(EnergyReading.expected_kwh_per_kwp.is_not(None), EnergyReading.actual_kwh_per_kwp.is_not(None))

    def _stored_daily_energy(self, db: Session, start: date, end: date, now_utc: datetime) -> list[DailyEnergy]:
        self._require()
        rows = db.execute(
            select(EnergyReading.local_date, func.sum(EnergyReading.expected_kwh_per_kwp),
                   func.sum(EnergyReading.actual_kwh_per_kwp))
            .where(EnergyReading.is_demo.is_(False), self._paired(), EnergyReading.local_date >= start,
                   EnergyReading.local_date <= end, EnergyReading.ts_utc <= to_naive_utc(now_utc))
            .group_by(EnergyReading.local_date)
            .order_by(EnergyReading.local_date)
        ).all()
        return [DailyEnergy(day=r[0], expected_kwh_per_kwp=float(r[1]), actual_kwh_per_kwp=float(r[2])) for r in rows]

    def _bands(self, db: Session, start: date, end: date) -> list[str | None]:
        return list(db.scalars(select(DailyResult.band).where(
            DailyResult.is_demo.is_(False), DailyResult.date >= start, DailyResult.date <= end)))

    def system_status(self, db: Session, now_utc: datetime) -> str:
        """Dashboard: drop over all readings of the last 24 hours, mapped with the bands, and the worst
        inspection of the last 24 hours (spec §5.6)."""
        replay = self._require()
        return _status_last_24_hours(db, self, now_utc, replay.low, replay.medium, replay.high, replay.min_expected)

    def energy_status_last_7_days(self, db: Session, now_utc: datetime) -> str:
        from app.engine.status import energy_status

        self._require()
        today = local_date(now_utc, self.cfg.timezone)
        return energy_status(self._bands(db, today - timedelta(days=7), today - timedelta(days=1)))

    def anomaly_cases(self, db: Session, start: date, end: date, now_utc: datetime) -> list[CaseRecord]:
        self._require()
        last_closed = local_date(now_utc, self.cfg.timezone) - timedelta(days=1)
        rows = db.scalars(select(AnomalyCase).where(
            AnomalyCase.is_demo.is_(False), AnomalyCase.date >= start, AnomalyCase.date <= min(end, last_closed))
            .order_by(AnomalyCase.date))
        return [CaseRecord(r.date, r.drop_pct, r.band) for r in rows]

    def period_status(self, db: Session, start: date, end: date, now_utc: datetime) -> str:
        """Closed days of the period (today may be in the period but has no band yet) and the worst inspection of
        the period."""
        from app.engine.status import energy_status, image_status, overall_status

        self._require()
        last_closed = local_date(now_utc, self.cfg.timezone) - timedelta(days=1)
        energy = energy_status(self._bands(db, start, min(end, last_closed)))
        return overall_status(energy, image_status(_classes_in_period(db, self.cfg, self, start, end, now_utc)))

    def inspection_filter(self):
        from app.services.panel_condition import user_analyses

        return user_analyses()  # the user's analyses, not the Demo Dataset seed

    # --- Decision Engine evidence (Session 9) ------------------------------------------------------------
    def estimator_limits(self) -> EstimatorLimits | None:
        replay = self._require()
        d = self.cfg.diagnosis
        factors = getattr(replay.estimator, "factors", {})
        return EstimatorLimits(
            daily_error_pct=replay.estimator.daily_mape,
            backup_sensor_max_apparent_drop_pct=backup_sensor_max_apparent_drop(d.get("backup_sensor_ratio_range"),
                                                                                factors),
            margin_pct=float(d["estimator_margin_pct"]),
        )

    def _stop_rule(self) -> tuple[float, float, int]:
        """A production stop: irradiance >= outage_irradiance_min_wm2 with production below outage_power_max_fraction
        of the rating (the outage rule of the data preparation, docs/DATA_REPORT.md section 4.5)."""
        e = self.cfg.raw["energy_data"]
        minutes = int(e["interval_minutes"])
        return float(e["outage_irradiance_min_wm2"]), float(e["outage_power_max_fraction"]) * minutes / 60.0, minutes

    def _stopped_condition(self):
        irr_min, kwh_max, _ = self._stop_rule()
        return and_(EnergyReading.irradiance >= irr_min, EnergyReading.actual_kwh_per_kwp.is_not(None),
                    EnergyReading.actual_kwh_per_kwp < kwh_max)

    def case_evidence(self, db: Session, case: CaseRecord, cache: dict[str, Any]) -> DayEvidence:
        replay = self._require()
        d = self.cfg.diagnosis
        day = case.day
        _, _, minutes = self._stop_rule()
        stopped = db.scalar(select(func.count()).select_from(EnergyReading).where(
            EnergyReading.is_demo.is_(False), EnergyReading.local_date == day, self._stopped_condition())) or 0
        daylight = float(self.cfg.raw["daylight_irradiance_min_wm2"])
        temp = db.scalar(select(func.avg(EnergyReading.temperature)).where(
            EnergyReading.is_demo.is_(False), EnergyReading.local_date == day,
            EnergyReading.irradiance >= daylight, EnergyReading.temperature.is_not(None)))
        source_day = db.scalar(select(func.min(EnergyReading.source_day)).where(
            EnergyReading.is_demo.is_(False), EnergyReading.local_date == day))
        ratio, ref_days = self._sunlight_ratio(db, day, int(d["sunlight_reference_days"]))
        return DayEvidence(
            day=day, drop_pct=case.drop_pct, band=case.band, detailed=True, weather_accounted=True,
            stopped_minutes=int(stopped) * minutes,
            daytime_temp_c=float(temp) if temp is not None else None,
            sunlight_ratio=ratio, sunlight_reference_days=ref_days,
            backup_sensor_share=self._backup_share(source_day),
            monthly_bias=self._monthly_bias(db, day, source_day, cache),
        )

    def _sunlight_ratio(self, db: Session, day: date, ref_days: int) -> tuple[float | None, int]:
        """The day's expected energy (computed from measured sunlight) / the mean of the previous ref_days days;
        None unless at least half of those days have a result."""
        own = db.scalar(select(DailyResult.expected_kwh_per_kwp).where(
            DailyResult.is_demo.is_(False), DailyResult.date == day))
        ref = [float(v) for v in db.scalars(select(DailyResult.expected_kwh_per_kwp).where(
            DailyResult.is_demo.is_(False), DailyResult.date >= day - timedelta(days=ref_days),
            DailyResult.date < day, DailyResult.expected_kwh_per_kwp.is_not(None)))]
        if own is None or len(ref) * 2 < ref_days or sum(ref) <= 0:
            return None, ref_days
        return float(own) / (sum(ref) / len(ref)), ref_days

    def _backup_share(self, source_day: str | None) -> float | None:
        """Share of the day's expected energy computed from the backup sunlight sensor (pyranometer)."""
        replay = self._require()
        if not source_day:
            return None
        intervals = replay.dataset.days.get(date.fromisoformat(source_day))
        if not intervals:
            return None
        hours = replay.dataset.interval_minutes / 60.0
        total = backup = 0.0
        for iv, e in zip(intervals, replay.estimator.expected_for_day(intervals, date.fromisoformat(source_day), hours)):
            if e:
                total += e
                if iv.irradiance_source == "pyranometer":
                    backup += e
        return backup / total if total > 0 else None

    def _month_rows(self, db: Session, month: int, cache: dict[str, Any]) -> list[tuple[date, str | None, float, bool]]:
        """(date, source day, signed drop %, has a production stop) of every evaluated day of a calendar month."""
        key = f"month:{month}"
        if key in cache:
            return cache[key]
        replay = self._require()
        results = db.execute(select(DailyResult.date, DailyResult.expected_kwh_per_kwp, DailyResult.actual_kwh_per_kwp)
                             .where(DailyResult.is_demo.is_(False), DailyResult.drop_pct.is_not(None),
                                    func.strftime("%m", DailyResult.date) == f"{month:02d}")).all()
        dates = [r[0] for r in results]
        sources = dict(db.execute(select(EnergyReading.local_date, func.min(EnergyReading.source_day))
                                  .where(EnergyReading.is_demo.is_(False), EnergyReading.local_date.in_(dates))
                                  .group_by(EnergyReading.local_date)).all()) if dates else {}
        _, _, minutes = self._stop_rule()
        min_stop = int(self.cfg.diagnosis["min_stopped_minutes"])
        stops = dict(db.execute(select(EnergyReading.local_date, func.count())
                                .where(EnergyReading.is_demo.is_(False), EnergyReading.local_date.in_(dates),
                                       self._stopped_condition())
                                .group_by(EnergyReading.local_date)).all()) if dates else {}
        rows = [(r[0], sources.get(r[0]), (float(r[1]) - float(r[2])) / float(r[1]) * 100.0,
                 stops.get(r[0], 0) * minutes >= min_stop)
                for r in results if r[1] is not None and r[2] is not None and r[1] >= replay.min_expected]
        cache[key] = rows
        return rows

    def _monthly_bias(self, db: Session, day: date, source_day: str | None, cache: dict[str, Any]) -> MonthlyBias:
        """Median signed drop of the month's other evaluated days, one value per distinct source day (replayed
        years share source days), without days with a production stop. The caller decides if the days suffice."""
        per_source: dict[str, float] = {}
        for d, src, signed, stopped in self._month_rows(db, day.month, cache):
            if d == day or stopped or src is None or src == source_day:
                continue
            per_source.setdefault(src, signed)
        values = list(per_source.values())
        return MonthlyBias(month=day.month, bias_pct=statistics.median(values) if values else 0.0, days=len(values))

    def latest_alert(self, db: Session) -> AlertRecord | None:
        alerts = self.list_alerts(db, limit=1)
        return alerts[0] if alerts else None

    def list_alerts(self, db: Session, limit: int | None = None) -> list[AlertRecord]:
        not_seed = or_(Alert.dedupe_key.is_(None), ~Alert.dedupe_key.like("demo:%"))
        # Session 16: an alert resolved automatically (a later Clean analysis of its panel) stays stored, not listed
        query = select(Alert).where(not_seed, Alert.resolved_at.is_(None)).order_by(Alert.created_at.desc(), text("alerts.rowid DESC"))
        if limit is not None:
            query = query.limit(limit)
        return [_alert_record(row) for row in db.scalars(query)]


def _status_last_24_hours(db: Session, source: DataSource, now_utc: datetime, low: float, medium: float, high: float,
                          min_expected: float) -> str:
    """Dashboard System Status (spec §5.6): the drop over all paired readings of the last 24 hours, mapped with the
    bands, and the worst inspection of the last 24 hours; the worse of the two (one shared rule, D8)."""
    lo = now_utc - timedelta(hours=24)
    paired = and_(EnergyReading.expected_kwh_per_kwp.is_not(None), EnergyReading.actual_kwh_per_kwp.is_not(None))
    expected, actual = db.execute(
        select(func.sum(EnergyReading.expected_kwh_per_kwp), func.sum(EnergyReading.actual_kwh_per_kwp))
        .where(EnergyReading.is_demo.is_(source.is_demo), paired, EnergyReading.ts_utc > to_naive_utc(lo),
               EnergyReading.ts_utc <= to_naive_utc(now_utc))
    ).one()
    drop = None
    if expected is not None and expected >= min_expected:
        drop = drop_pct(float(expected), float(actual))
    energy = status_for_band(band_for_drop(drop, low, medium, high))
    classes = db.scalars(select(Inspection.class_name).where(
        source.inspection_filter(), Inspection.created_at > to_naive_utc(lo),
        Inspection.created_at <= to_naive_utc(now_utc)))
    return overall_status(energy, image_status(classes))


def _classes_in_period(db: Session, cfg: AppConfig, source: DataSource, start: date, end: date,
                       now_utc: datetime) -> list[str]:
    """Inspection classes of local dates start..end (Asia/Amman), up to now, of the source's own records."""
    tz = cfg.timezone
    lo = to_naive_utc(local_to_utc(start, time(0, 0), tz))
    hi = min(to_naive_utc(local_to_utc(end + timedelta(days=1), time(0, 0), tz)),
             to_naive_utc(now_utc) + timedelta(microseconds=1))
    return list(db.scalars(select(Inspection.class_name).where(
        source.inspection_filter(), Inspection.created_at >= lo, Inspection.created_at < hi)))


def make_data_source(cfg: AppConfig, dataset: DemoDataset | None) -> DataSource:
    if cfg.data_source == "demo":
        if dataset is None:
            raise RuntimeError("data_source is demo but the Demo Dataset was not loaded")
        return DemoDataSource(cfg, dataset, cfg.path("demo_dataset"))
    return RealDataSource(cfg)
