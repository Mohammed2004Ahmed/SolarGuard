"""Loads and validates the central Demo Dataset (spec §5.7). The only module that reads the JSON file."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path

from app.core import texts


class DemoDatasetError(RuntimeError):
    pass


@dataclass(frozen=True)
class DemoDay:
    day_offset: int
    expected_kwh_per_kwp: float
    actual_kwh_per_kwp: float


@dataclass(frozen=True)
class DemoInspection:
    day_offset: int
    local_time: time
    class_name: str


@dataclass(frozen=True)
class DemoEnergyAlert:
    day_offset: int
    priority: str


@dataclass(frozen=True)
class DemoCase:
    day_offset: int
    band: str


@dataclass(frozen=True)
class DemoDataset:
    version: int
    interval_minutes: int
    interval_shape: dict[int, float]          # local end hour -> fraction of the day
    daily_profile: tuple[DemoDay, ...]        # sorted by day_offset, contiguous, ending at 0
    system_status: str
    energy_status_last_7_days: str
    classifier_confidence_pct: dict[str, float]
    inspections: tuple[DemoInspection, ...]
    energy_alerts: tuple[DemoEnergyAlert, ...]
    anomaly_cases: tuple[DemoCase, ...]
    report_status_last_30_days: str

    @property
    def profile_length(self) -> int:
        return len(self.daily_profile)

    @property
    def first_offset(self) -> int:
        return self.daily_profile[0].day_offset

    def day_for_date(self, day: date, anchor: date) -> tuple[int, DemoDay]:
        """Profile entry for a calendar date. Offsets inside the profile map directly; other dates cycle
        through the profile, so a date always gets the same values. Returns (profile index, day)."""
        offset = (day - anchor).days
        index = (offset - self.first_offset) % self.profile_length
        return index, self.daily_profile[index]

    def day_for_offset(self, offset: int) -> DemoDay:
        for d in self.daily_profile:
            if d.day_offset == offset:
                return d
        raise DemoDatasetError(f"Demo Dataset has no daily_profile entry for day_offset {offset}")


def _parse_time(value: str) -> time:
    hh, mm = value.split(":")
    return time(int(hh), int(mm))


def load_demo_dataset(path: Path) -> DemoDataset:
    if not path.exists():
        raise DemoDatasetError(f"Demo Dataset not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise DemoDatasetError(f"Demo Dataset is not valid JSON: {exc}") from exc
    try:
        energy = raw["energy"]
        shape = {int(h): float(f) for h, f in energy["interval_shape_by_local_end_hour"].items()}
        profile = tuple(
            DemoDay(int(d["day_offset"]), float(d["expected_kwh_per_kwp"]), float(d["actual_kwh_per_kwp"]))
            for d in sorted(energy["daily_profile"], key=lambda d: d["day_offset"])
        )
        ds = DemoDataset(
            version=int(raw["version"]),
            interval_minutes=int(energy["interval_minutes"]),
            interval_shape=shape,
            daily_profile=profile,
            system_status=str(raw["system_status"]),
            energy_status_last_7_days=str(raw["energy_status_last_7_days"]),
            classifier_confidence_pct={k: float(v) for k, v in raw["classifier_confidence_pct"].items()},
            inspections=tuple(
                DemoInspection(int(i["day_offset"]), _parse_time(i["local_time"]), str(i["class"]))
                for i in raw["inspections"]
            ),
            energy_alerts=tuple(
                DemoEnergyAlert(int(a["day_offset"]), str(a["priority"])) for a in raw["energy_alerts"]
            ),
            anomaly_cases=tuple(DemoCase(int(c["day_offset"]), str(c["band"])) for c in raw["anomaly_cases"]),
            report_status_last_30_days=str(raw["report_status_last_30_days"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise DemoDatasetError(f"Demo Dataset is malformed: {exc}") from exc
    _validate(ds)
    return ds


def _validate(ds: DemoDataset) -> None:
    if ds.interval_minutes != 60:
        raise DemoDatasetError("Demo Dataset: only interval_minutes = 60 is supported")
    if any(not (1 <= h <= 24) for h in ds.interval_shape):
        raise DemoDatasetError("Demo Dataset: interval end hours must be 1..24")
    if any(f < 0 for f in ds.interval_shape.values()) or not math.isclose(
        sum(ds.interval_shape.values()), 1.0, abs_tol=1e-6
    ):
        raise DemoDatasetError("Demo Dataset: interval shape fractions must be >= 0 and sum to 1")
    offsets = [d.day_offset for d in ds.daily_profile]
    if not offsets or offsets[-1] != 0 or offsets != list(range(offsets[0], 1)):
        raise DemoDatasetError("Demo Dataset: daily_profile offsets must be contiguous and end at 0")
    if any(d.expected_kwh_per_kwp < 0 or d.actual_kwh_per_kwp < 0 for d in ds.daily_profile):
        raise DemoDatasetError("Demo Dataset: energy values must be >= 0")
    if ds.system_status not in texts.SYSTEM_STATUSES:
        raise DemoDatasetError(f"Demo Dataset: system_status must be one of {texts.SYSTEM_STATUSES}")
    if ds.energy_status_last_7_days not in texts.SYSTEM_STATUSES:
        raise DemoDatasetError(f"Demo Dataset: energy_status_last_7_days must be one of {texts.SYSTEM_STATUSES}")
    if set(ds.classifier_confidence_pct) != set(texts.CLASS_NAMES):
        raise DemoDatasetError("Demo Dataset: classifier_confidence_pct must list exactly the five classes")
    if any(not (0 < v <= 100) for v in ds.classifier_confidence_pct.values()):
        raise DemoDatasetError("Demo Dataset: confidences must be in (0, 100]")
    for insp in ds.inspections:
        if insp.class_name not in texts.CLASS_NAMES:
            raise DemoDatasetError(f"Demo Dataset: unknown inspection class {insp.class_name!r}")
        if insp.day_offset >= 0:
            raise DemoDatasetError("Demo Dataset: inspections must lie before the anchor date (offset < 0)")
    for alert in ds.energy_alerts:
        if alert.priority not in texts.PRIORITIES:
            raise DemoDatasetError(f"Demo Dataset: unknown energy alert priority {alert.priority!r}")
        if alert.day_offset >= 0:
            raise DemoDatasetError("Demo Dataset: energy alerts must be for closed days (offset < 0)")
        ds.day_for_offset(alert.day_offset)
    if ds.report_status_last_30_days not in texts.SYSTEM_STATUSES:
        raise DemoDatasetError(f"Demo Dataset: report_status_last_30_days must be one of {texts.SYSTEM_STATUSES}")
    seen: set[int] = set()
    for case in ds.anomaly_cases:
        if case.band not in texts.PRIORITIES:
            raise DemoDatasetError(f"Demo Dataset: unknown anomaly case band {case.band!r}")
        if case.day_offset in seen:
            raise DemoDatasetError("Demo Dataset: each anomaly case day may appear once")
        seen.add(case.day_offset)
        ds.day_for_offset(case.day_offset)
