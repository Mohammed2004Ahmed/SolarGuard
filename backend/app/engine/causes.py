"""Evidence checks of the Decision Engine (Session 9). Pure functions, no database access.

Labels are strictly evidence-based (approved plan):
* Confirmed - only an observation that measured data or a photo shows directly. Never a cause of a drop.
* Possible  - a cause that fits the data but is not proven. Every cause of a drop is at most Possible.
* Ruled out - the data contradicts the cause; the evidence is stated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

CONFIRMED = "Confirmed"
POSSIBLE = "Possible"
RULED_OUT = "Ruled out"


@dataclass(frozen=True)
class MonthlyBias:
    """How far actual energy typically falls below the estimate in one calendar month: the median signed drop of
    that month's evaluated days (distinct source days, without days with a measured production stop and without
    the case day itself)."""
    month: int
    bias_pct: float
    days: int


@dataclass(frozen=True)
class DayEvidence:
    """What the data says about one case day. Fields that cannot be measured stay None; `detailed` is False when
    only the drop and its band are known (demo data has no interval measurements)."""
    day: date
    drop_pct: float
    band: str
    detailed: bool = False
    weather_accounted: bool = False        # expected energy was computed from the sunlight measured at the time
    stopped_minutes: int = 0               # near-zero production while strong sunlight was measured
    daytime_temp_c: float | None = None    # mean air temperature of the daylight intervals
    sunlight_ratio: float | None = None    # the day's sunlight-based expected energy / reference-days average
    sunlight_reference_days: int = 0
    backup_sensor_share: float | None = None  # share of expected energy computed from the backup sunlight sensor
    monthly_bias: MonthlyBias | None = None


@dataclass(frozen=True)
class EstimatorLimits:
    """Known limitations of the temporary expected-energy estimate (until the trained model, Session 10)."""
    daily_error_pct: float | None                    # measured daily error (models/energy_baseline.json)
    backup_sensor_max_apparent_drop_pct: float | None  # from a documented calibration limitation; None = none
    margin_pct: float


@dataclass(frozen=True)
class DiagnosisRules:
    inspection_context_days: int
    min_stopped_minutes: int
    high_temperature_c: float
    low_sunlight_ratio: float
    monthly_bias_min_days: int
    monthly_bias_min_pct: float
    backup_sensor_min_share: float
    estimator: EstimatorLimits | None   # None: the data source has no estimator (demo data)


def production_stopped(ev: DayEvidence, rules: DiagnosisRules) -> bool:
    return ev.detailed and ev.stopped_minutes >= rules.min_stopped_minutes


def high_temperature(ev: DayEvidence, rules: DiagnosisRules) -> bool:
    return ev.detailed and ev.daytime_temp_c is not None and ev.daytime_temp_c >= rules.high_temperature_c


def low_sunlight(ev: DayEvidence, rules: DiagnosisRules) -> bool:
    return ev.detailed and ev.sunlight_ratio is not None and ev.sunlight_ratio < rules.low_sunlight_ratio


def estimator_within_daily_error(ev: DayEvidence, rules: DiagnosisRules) -> bool:
    """(A) The drop is no larger than the estimator's measured daily error plus the margin."""
    lim = rules.estimator
    return (ev.detailed and lim is not None and lim.daily_error_pct is not None
            and ev.drop_pct <= lim.daily_error_pct + lim.margin_pct)


def estimator_monthly_bias(ev: DayEvidence, rules: DiagnosisRules) -> bool:
    """(B) Days of the same calendar month are systematically below the estimate, measured on enough days, and the
    drop is within that bias plus the margin. Too few days: no evidence, not reported."""
    lim, mb = rules.estimator, ev.monthly_bias
    return (ev.detailed and lim is not None and mb is not None
            and mb.days >= rules.monthly_bias_min_days
            and mb.bias_pct >= rules.monthly_bias_min_pct
            and ev.drop_pct <= mb.bias_pct + lim.margin_pct)


def estimator_backup_sensor(ev: DayEvidence, rules: DiagnosisRules) -> bool:
    """(C) Using the backup sensor is not evidence by itself: it counts only with a documented calibration
    limitation (backup_sensor_max_apparent_drop_pct) and a drop within the deviation it allows plus the margin."""
    lim = rules.estimator
    return (ev.detailed and lim is not None and lim.backup_sensor_max_apparent_drop_pct is not None
            and ev.backup_sensor_share is not None and ev.backup_sensor_share >= rules.backup_sensor_min_share
            and ev.drop_pct <= lim.backup_sensor_max_apparent_drop_pct + lim.margin_pct)


def backup_sensor_max_apparent_drop(ratio_range: list[float] | tuple[float, ...] | None,
                                    factors: dict[str, float]) -> float | None:
    """The largest apparent drop the backup sensor can cause, from the documented seasonal range of the ratio
    main sensor / backup sensor (docs/DATA_REPORT.md section 4) and the two calibration factors.

    Expected from the backup sensor = backup x f_backup; from the main sensor = ratio x backup x f_main. With the
    lowest documented ratio the backup estimate is the most too high: apparent drop = 1 - ratio_min x f_main /
    f_backup. None when no limitation is documented or the estimate can only be too low."""
    if not ratio_range or "ghi" not in factors or "pyranometer" not in factors:
        return None
    apparent = (1.0 - min(ratio_range) * factors["ghi"] / factors["pyranometer"]) * 100.0
    return apparent if apparent > 0 else None
