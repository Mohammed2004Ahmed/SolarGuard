"""Clean and prepare the real energy dataset (spec §5.2, Session 7). One command:

    cd backend
    .venv\\Scripts\\python -m app.energy_data.prepare

Reads `paths.energy_dataset` (Data/Dataset/Yulara_2025.csv) READ-ONLY and writes three new files:

* `paths.energy_prepared`     – the cleaned 5-minute series with quality flags (Data/Prepared/..., not in git)
* `paths.energy_data_report`  – what was found and what was done (models/energy_data_report.json)
* `paths.energy_baseline`     – the interim expected-energy estimator and its test metrics (models/energy_baseline.json)

Nothing is invented: a missing or invalid value stays missing (empty in the CSV) and is flagged. The original
file is hashed before and after; the command fails if it changed or if an output path points at it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

TS = "timestamp"
POWER = "3050_Total_Site_PV_Generation_Active_Power"
GHI = "3052_Environment_DG_Weather_Station_Global_Horizontal_Radiation"
PYR = "3052_Environment_DG_Weather_Station_Pyranometer_1"
TEMP = "3052_Environment_DG_Weather_Station_Weather_Temperature_Celsius"
USED_COLUMNS = (TS, POWER, GHI, PYR, TEMP)
UNITS = {POWER: "kW (site AC active power)", GHI: "W/m²", PYR: "W/m²", TEMP: "°C"}

# Quality flags of one 5-minute interval (several may apply; joined with "|" in the CSV).
F_NO_ROW = "no_row"                      # the grid slot has no row in the original file
F_POWER_MISSING = "power_missing"        # production empty in the original
F_POWER_FROZEN = "power_frozen"          # (almost) unchanged non-zero value for >= 1 hour, or production at
                                         # night: a frozen logger value
F_IRR_MISSING = "irradiance_missing"     # neither gauge has a valid value
F_IRR_FALLBACK = "irradiance_pyranometer"  # GHI invalid, the pyranometer value is used
F_TEMP_MISSING = "temperature_missing"

PREPARED_COLUMNS = (
    "ts_local", "local_date", "power_kw", "actual_kwh_per_kwp", "irradiance_wm2", "irradiance_source",
    "temperature_c", "day_valid", "quality",
)


class PreparationError(RuntimeError):
    """A critical problem: the command stops and nothing is written."""


@dataclass(frozen=True)
class PrepSettings:
    interval_minutes: int = 5
    error_code: float = 99999.9
    irradiance_min_wm2: float = -20.0
    irradiance_max_wm2: float = 1300.0
    temperature_min_c: float = -30.0
    temperature_max_c: float = 70.0
    valid_day_start_hour: int = 6
    valid_day_end_hour: int = 18
    valid_day_min_coverage: float = 0.70
    frozen_power_min_intervals: int = 12
    frozen_power_min_kw: float = 1.0
    frozen_power_tolerance_kw: float = 0.05
    night_hours: tuple[int, int] = (21, 4)
    daylight_irradiance_min_wm2: float = 10.0
    outage_irradiance_min_wm2: float = 200.0
    outage_power_max_fraction: float = 0.02
    train_fraction: float = 0.70
    validation_fraction: float = 0.15
    min_valid_days: int = 300
    source_rated_capacity_kw: float | None = None

    @classmethod
    def from_config(cls, raw: dict[str, Any]) -> "PrepSettings":
        e = raw["energy_data"]
        return cls(
            interval_minutes=int(e["interval_minutes"]),
            error_code=float(e["error_code"]),
            irradiance_min_wm2=float(e["irradiance_valid_range_wm2"][0]),
            irradiance_max_wm2=float(e["irradiance_valid_range_wm2"][1]),
            temperature_min_c=float(e["temperature_valid_range_c"][0]),
            temperature_max_c=float(e["temperature_valid_range_c"][1]),
            valid_day_start_hour=int(e["valid_day_hours"][0]),
            valid_day_end_hour=int(e["valid_day_hours"][1]),
            valid_day_min_coverage=float(e["valid_day_min_coverage"]),
            frozen_power_min_intervals=int(e["frozen_power_min_intervals"]),
            frozen_power_min_kw=float(e["frozen_power_min_kw"]),
            frozen_power_tolerance_kw=float(e["frozen_power_tolerance_kw"]),
            night_hours=(int(e["night_hours"][0]), int(e["night_hours"][1])),
            daylight_irradiance_min_wm2=float(raw["daylight_irradiance_min_wm2"]),
            outage_irradiance_min_wm2=float(e["outage_irradiance_min_wm2"]),
            outage_power_max_fraction=float(e["outage_power_max_fraction"]),
            train_fraction=float(e["split"]["train"]),
            validation_fraction=float(e["split"]["validation"]),
            min_valid_days=int(e["min_valid_days"]),
            source_rated_capacity_kw=(float(e["source_rated_capacity_kw"])
                                      if e.get("source_rated_capacity_kw") not in (None, "") else None),
        )

    @property
    def interval_hours(self) -> float:
        return self.interval_minutes / 60.0

    @property
    def daytime_slots(self) -> int:
        return (self.valid_day_end_hour - self.valid_day_start_hour) * 60 // self.interval_minutes


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --- loading ------------------------------------------------------------------------------------

def load_raw(path: Path) -> pd.DataFrame:
    """Read only the used columns. Raises PreparationError when a required column is missing."""
    header = pd.read_csv(path, nrows=0).columns
    missing = [c for c in USED_COLUMNS if c not in header]
    if missing:
        raise PreparationError(f"The dataset is missing required columns: {', '.join(missing)}")
    df = pd.read_csv(path, usecols=list(USED_COLUMNS))
    for c in (POWER, GHI, PYR, TEMP):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df[TS] = pd.to_datetime(df[TS], errors="coerce", format="%Y-%m-%d %H:%M:%S")
    bad = int(df[TS].isna().sum())
    if bad:
        raise PreparationError(f"{bad} timestamps could not be read; the dataset is not usable as a time series.")
    return df


def snap_to_grid(df: pd.DataFrame, s: PrepSettings) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Put every row on the regular 5-minute grid of whole days.

    Rows a few seconds off the grid are moved to the nearest slot. When two rows land in one slot the
    on-grid row wins and only its empty values are filled from the other row (so no value is averaged or
    invented). Slots without any row stay empty and are flagged `no_row`."""
    freq = f"{s.interval_minutes}min"
    df = df.copy()
    df["slot"] = df[TS].dt.round(freq)
    df["on_grid"] = df[TS] == df["slot"]
    df = df.sort_values(["slot", "on_grid"], ascending=[True, False])
    merged = df.groupby("slot", sort=True)[[POWER, GHI, PYR, TEMP]].first()  # first non-null per column
    grid = pd.date_range(merged.index.min().floor("D"), merged.index.max().floor("D") + pd.Timedelta(days=1),
                         freq=freq, inclusive="left")
    out = merged.reindex(grid)
    out.index.name = "ts_local"
    out["no_row"] = ~out.index.isin(merged.index)
    intervals = df[TS].sort_values().diff().dropna()
    stats = {
        "rows": int(len(df)),
        "duplicate_timestamps": int(df[TS].duplicated().sum()),
        "fully_duplicated_rows": int(df.duplicated(subset=list(USED_COLUMNS)).sum()),
        "rows_off_grid": int((~df["on_grid"]).sum()),
        "rows_merged_into_an_existing_slot": int(len(df) - len(merged)),
        "regular_5_minute_steps": int((intervals == pd.Timedelta(freq)).sum()),
        "irregular_steps": int((intervals != pd.Timedelta(freq)).sum()),
        "grid_slots": int(len(grid)),
        "grid_slots_without_row": int(out["no_row"].sum()),
        "first_timestamp": str(df[TS].min()),
        "last_timestamp": str(df[TS].max()),
    }
    return out, stats


# --- cleaning -----------------------------------------------------------------------------------

def _is_error_code(series: pd.Series, code: float) -> pd.Series:
    return (series - code).abs() < 0.01  # stored as float32 in the source (99999.898...)


def frozen_runs(power: pd.Series, min_intervals: int, min_kw: float, tolerance_kw: float = 0.0) -> pd.Series:
    """True where a non-zero value stays (almost) the same for at least `min_intervals` consecutive slots:
    every step changes by at most `tolerance_kw`. A real 1 MW plant never holds its power within a few watts
    for an hour; this is a frozen logger value (seen in the file running into the night)."""
    v = power.where(power.abs() >= min_kw)
    change = ((v - v.shift()).abs() > tolerance_kw) | v.isna() | v.shift().isna()
    run_id = change.cumsum()
    run_len = v.groupby(run_id).transform("size")
    return v.notna() & (run_len >= min_intervals)


def night_production(power: pd.Series, night_hours: tuple[int, int], min_kw: float) -> pd.Series:
    """True where production is reported in the night hours (no sun at the site in any season)."""
    h = power.index.hour
    start, end = night_hours
    night = (h >= start) | (h < end)
    return pd.Series(night, index=power.index) & (power >= min_kw)


def rated_capacity_kw(configured_kw: float | None, source_info: Path | None,
                      cleaned_power: pd.Series) -> tuple[float, str]:
    """Rated (nameplate) capacity of the source installation, in this order: the configured value
    (`energy_data.source_rated_capacity_kw`, documented in docs/DATA_REPORT.md), a rating stated in SOURCE.txt
    (e.g. '1.8 MW', '1800 kWp'), or the spec's statistical fallback, the 99th percentile of the cleaned
    production (a production level, not a rating)."""
    if configured_kw is not None:
        if not math.isfinite(configured_kw) or configured_kw <= 0:
            raise PreparationError(f"Invalid source_rated_capacity_kw: {configured_kw}")
        return configured_kw, "configured nameplate rating of the source installation"
    if source_info is not None and source_info.exists():
        text = source_info.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(MWp|MW|kWp|kW)\b", text)
        if m:
            value = float(m.group(1).replace(",", "."))
            return (value * 1000.0 if m.group(2).startswith("M") else value), f"SOURCE.txt ({m.group(0)})"
    p99 = float(cleaned_power.dropna().quantile(0.99))
    if not math.isfinite(p99) or p99 <= 0:
        raise PreparationError("The rated capacity cannot be determined: production has no positive values.")
    return p99, "fallback: 99th percentile of the cleaned production (not a nameplate rating)"


def clean(grid: pd.DataFrame, s: PrepSettings, source_info: Path | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Apply the cleaning rules. Returns the prepared frame (index ts_local) and counts of what changed."""
    out = pd.DataFrame(index=grid.index)
    flags: dict[str, pd.Series] = {F_NO_ROW: grid["no_row"]}

    # Production: error code -> missing; frozen runs -> missing; small negative night values -> 0.
    power = grid[POWER].where(~_is_error_code(grid[POWER], s.error_code))
    flags[F_POWER_MISSING] = power.isna() & ~grid["no_row"]
    frozen = frozen_runs(power, s.frozen_power_min_intervals, s.frozen_power_min_kw, s.frozen_power_tolerance_kw)
    frozen |= night_production(power, s.night_hours, s.frozen_power_min_kw)
    flags[F_POWER_FROZEN] = frozen
    power = power.where(~frozen)
    negatives = power < 0
    power = power.clip(lower=0)
    rated, rated_method = rated_capacity_kw(s.source_rated_capacity_kw, source_info, power)
    out["power_kw"] = power
    out["actual_kwh_per_kwp"] = power / rated * s.interval_hours

    # Irradiance: GHI, else the pyranometer; invalid = error code or outside the valid range.
    def valid_irr(col: pd.Series) -> pd.Series:
        ok = ~_is_error_code(col, s.error_code) & col.between(s.irradiance_min_wm2, s.irradiance_max_wm2)
        return col.where(ok)

    ghi, pyr = valid_irr(grid[GHI]), valid_irr(grid[PYR])
    irr = ghi.fillna(pyr)
    source = pd.Series(np.where(ghi.notna(), "ghi", np.where(pyr.notna(), "pyranometer", "")), index=grid.index)
    flags[F_IRR_FALLBACK] = ghi.isna() & pyr.notna()
    flags[F_IRR_MISSING] = irr.isna()
    irr_negative = irr < 0
    out["irradiance_wm2"] = irr.clip(lower=0)  # small negative night offsets of the sensor -> 0
    out["irradiance_source"] = source

    temp = grid[TEMP].where(~_is_error_code(grid[TEMP], s.error_code))
    temp = temp.where(temp.between(s.temperature_min_c, s.temperature_max_c))
    flags[F_TEMP_MISSING] = temp.isna()
    out["temperature_c"] = temp

    out["local_date"] = out.index.normalize().date
    names = list(flags)
    matrix = np.column_stack([flags[n].to_numpy(dtype=bool) for n in names])
    out["quality"] = ["|".join(n for n, f in zip(names, row) if f) or "ok" for row in matrix]

    counts = {
        "rated_capacity_kw": rated,
        "rated_capacity_method": rated_method,
        "power": {
            "missing_in_original": int(flags[F_POWER_MISSING].sum()),
            "frozen_values_removed": int(frozen.sum()),
            "negative_values_set_to_zero": int(negatives.sum()),
            "max_kw_after_cleaning": float(power.max()),
            "max_as_fraction_of_rated": round(float(power.max() / rated), 3),
            "p99_kw": round(float(power.quantile(0.99)), 1),
            "values_above_rated": int((power > rated).sum()),
        },
        "irradiance": {
            "ghi_valid": int(ghi.notna().sum()),
            "ghi_error_code_99999_9": int(_is_error_code(grid[GHI], s.error_code).sum()),
            "ghi_out_of_range_or_missing": int(ghi.isna().sum()),
            "filled_from_pyranometer": int(flags[F_IRR_FALLBACK].sum()),
            "missing_after_fallback": int(irr.isna().sum()),
            "missing_after_fallback_pct": round(float(irr.isna().mean() * 100), 2),
            "negative_values_set_to_zero": int(irr_negative.sum()),
        },
        "temperature": {
            "missing_or_invalid": int(temp.isna().sum()),
            "min_c": float(temp.min()),
            "max_c": float(temp.max()),
        },
    }
    return out, counts


def frozen_episodes(grid: pd.DataFrame, prepared: pd.DataFrame) -> list[dict[str, Any]]:
    """The frozen-value runs, for the report."""
    mask = prepared["quality"].str.contains(F_POWER_FROZEN, regex=False)
    if not mask.any():
        return []
    run_id = (mask != mask.shift()).cumsum()[mask]
    out = []
    for _, idx in run_id.groupby(run_id).groups.items():
        out.append({"start": str(idx.min()), "end": str(idx.max()), "intervals": int(len(idx)),
                    "value_kw": round(float(grid.loc[idx.min(), POWER]), 3)})
    return out


def day_table(prepared: pd.DataFrame, s: PrepSettings) -> pd.DataFrame:
    """One row per day: coverage of the 06:00-18:00 intervals and the validity decision (spec §5.2.1)."""
    hours = prepared.index.hour
    day = prepared[(hours >= s.valid_day_start_hour) & (hours < s.valid_day_end_hour)]
    both = day["power_kw"].notna() & day["irradiance_wm2"].notna()
    g = pd.DataFrame({
        "local_date": day["local_date"],
        "both": both,
        "power": day["power_kw"].notna(),
        "irr": day["irradiance_wm2"].notna(),
        "frozen": day["quality"].str.contains(F_POWER_FROZEN, regex=False),
    }).groupby("local_date")
    t = pd.DataFrame({
        "coverage": g["both"].sum() / s.daytime_slots,
        "power_coverage": g["power"].sum() / s.daytime_slots,
        "irradiance_coverage": g["irr"].sum() / s.daytime_slots,
        "frozen_intervals": g["frozen"].sum(),
    })
    t["valid"] = t["coverage"] >= s.valid_day_min_coverage

    def reason(r: pd.Series) -> str:
        if r.valid:
            return ""
        parts = []
        if r.frozen_intervals > 0:
            parts.append("frozen production values")
        if r.irradiance_coverage < s.valid_day_min_coverage:
            parts.append("irradiance missing")
        if r.power_coverage < s.valid_day_min_coverage and r.frozen_intervals == 0:
            parts.append("production missing")
        return ", ".join(parts) or "coverage below the threshold"

    t["reason"] = t.apply(reason, axis=1)
    daily = prepared.groupby("local_date").agg(
        actual_kwh_per_kwp=("actual_kwh_per_kwp", "sum"),
        insolation_kwh_m2=("irradiance_wm2", lambda x: x.sum() / 1000.0 * s.interval_hours),
    )
    return t.join(daily)


# --- the interim expected-energy baseline -------------------------------------------------------

def chronological_split(valid_days: list, s: PrepSettings) -> dict[str, list]:
    """70/15/15 by date, no shuffling (spec §5.3)."""
    n = len(valid_days)
    a = int(round(n * s.train_fraction))
    b = int(round(n * (s.train_fraction + s.validation_fraction)))
    return {"train": valid_days[:a], "validation": valid_days[a:b], "test": valid_days[b:]}


def outage_mask(df: pd.DataFrame, s: PrepSettings) -> pd.Series:
    """Quality filter for calibration: high irradiance with near-zero production (spec §5.3)."""
    return (df["irradiance_wm2"] >= s.outage_irradiance_min_wm2) & (
        df["actual_kwh_per_kwp"] < s.outage_power_max_fraction * s.interval_hours
    )


def baseline_expected(irradiance_wm2: pd.Series, source: pd.Series, factors: dict[str, float], s: PrepSettings) -> pd.Series:
    """expected kWh/kWp = irradiance/1000 x factor(source) x interval hours; 0 below the daylight threshold;
    missing irradiance -> missing (never filled)."""
    factor = source.map(factors)
    e = irradiance_wm2 / 1000.0 * factor * s.interval_hours
    e = e.where(irradiance_wm2 >= s.daylight_irradiance_min_wm2, 0.0)
    return e.where(irradiance_wm2.notna() & factor.notna())


def _metrics(rows: pd.DataFrame, s: PrepSettings) -> dict[str, Any]:
    """Interval metrics on daylight rows and daily_mape on daily paired sums."""
    d = rows[rows["irradiance_wm2"] >= s.daylight_irradiance_min_wm2]
    y, p = d["actual_kwh_per_kwp"], d["expected"]
    err = p - y
    ss_res = float((err ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    daily = rows.groupby("local_date")[["actual_kwh_per_kwp", "expected"]].sum()
    daily = daily[daily["expected"] > 0]
    ape = (daily["expected"] - daily["actual_kwh_per_kwp"]).abs() / daily["actual_kwh_per_kwp"].where(
        daily["actual_kwh_per_kwp"] > 0)
    return {
        "days": int(rows["local_date"].nunique()),
        "daylight_intervals": int(len(d)),
        "mae_kwh_per_kwp": float(err.abs().mean()),
        "rmse_kwh_per_kwp": float(math.sqrt((err ** 2).mean())),
        "r2": float(1 - ss_res / ss_tot) if ss_tot > 0 else None,
        "daily_mape_pct": float(ape.dropna().mean() * 100),
        "daily_median_ape_pct": float(ape.dropna().median() * 100),
        "daily_bias_pct": float((daily["expected"].sum() / daily["actual_kwh_per_kwp"].sum() - 1) * 100),
        # Days whose production is below half of the expected value: genuine drops in the source data (kept,
        # they are what the anomaly logic must detect), listed because they dominate the mean error.
        "days_below_half_of_expected": [
            str(d) for d, r in daily.iterrows() if r["actual_kwh_per_kwp"] < 0.5 * r["expected"]],
    }


def calibrate_baseline(prepared: pd.DataFrame, days: pd.DataFrame, s: PrepSettings) -> dict[str, Any]:
    valid_days = sorted(days.index[days["valid"]])
    split = chronological_split(valid_days, s)
    paired = prepared[prepared["power_kw"].notna() & prepared["irradiance_wm2"].notna()].copy()
    train = paired[paired["local_date"].isin(split["train"])
                   & (paired["irradiance_wm2"] >= s.daylight_irradiance_min_wm2) & ~outage_mask(paired, s)]
    factors: dict[str, float] = {}
    for src, rows in train.groupby("irradiance_source"):
        insolation = (rows["irradiance_wm2"] / 1000.0 * s.interval_hours).sum()
        if insolation > 0 and len(rows) >= 500:
            factors[str(src)] = float(rows["actual_kwh_per_kwp"].sum() / insolation)
    if "ghi" not in factors:
        raise PreparationError("Not enough GHI data in the training period to calibrate expected energy.")
    paired["expected"] = baseline_expected(paired["irradiance_wm2"], paired["irradiance_source"], factors, s)
    paired = paired[paired["expected"].notna()]
    metrics = {part: _metrics(paired[paired["local_date"].isin(ds)], s) for part, ds in split.items()}
    return {
        "method": "irradiance_baseline",
        "description": (
            "Interim expected energy until the trained prediction model (Session 10): measured irradiance of the "
            "interval x a performance factor calibrated on the training days, one factor per irradiance gauge "
            "(the GHI sensor and the fallback pyranometer read differently). 0 below the daylight threshold; "
            "no value when irradiance is missing."
        ),
        "performance_factors": factors,
        "daylight_irradiance_min_wm2": s.daylight_irradiance_min_wm2,
        "interval_minutes": s.interval_minutes,
        "split": {k: {"days": len(v), "first": str(v[0]) if v else None, "last": str(v[-1]) if v else None}
                  for k, v in split.items()},
        "metrics": metrics,
        "daily_mape": metrics["test"]["daily_mape_pct"],
    }


# --- the command --------------------------------------------------------------------------------

def _month_summary(days: pd.DataFrame) -> list[dict[str, Any]]:
    t = days.copy()
    t["month"] = [str(d)[:7] for d in t.index]
    out = []
    for month, g in t.groupby("month"):
        v = g[g["valid"]]
        out.append({"month": month, "days": int(len(g)), "valid_days": int(len(v)),
                    "mean_daily_kwh_per_kwp_valid_days": round(float(v["actual_kwh_per_kwp"].mean()), 3) if len(v) else None})
    return out


def prepare(dataset: Path, prepared_path: Path, report_path: Path, baseline_path: Path,
            s: PrepSettings, source_info: Path | None = None) -> dict[str, Any]:
    dataset = dataset.resolve()
    if not dataset.exists():
        raise PreparationError(f"Dataset not found: {dataset}")
    for out in (prepared_path, report_path, baseline_path):
        if out.resolve() == dataset:
            raise PreparationError(f"Refusing to write over the original dataset: {out}")
    before = sha256_file(dataset)

    raw = load_raw(dataset)
    grid, grid_stats = snap_to_grid(raw, s)
    prepared, counts = clean(grid, s, source_info)
    days = day_table(prepared, s)
    valid = days[days["valid"]]
    if len(valid) < s.min_valid_days:
        raise PreparationError(
            f"Only {len(valid)} valid days (need at least {s.min_valid_days}); the dataset is not reliable enough.")
    prepared["day_valid"] = prepared["local_date"].map(days["valid"]).fillna(False).astype(bool)
    baseline = calibrate_baseline(prepared, days, s)
    baseline["rated_capacity_kw"] = counts["rated_capacity_kw"]

    invalid = days[~days["valid"]]
    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_file": dataset.name,
        "source_sha256": before,
        "columns_used": {c: UNITS.get(c, "") for c in USED_COLUMNS if c != TS},
        "timestamps": {**grid_stats, "time_zone": "site local time, no offset in the file (Yulara, Australia)"},
        "cleaning": counts,
        "frozen_power_episodes": frozen_episodes(grid, prepared),
        "days": {
            "total": int(len(days)),
            "first": str(days.index.min()),
            "last": str(days.index.max()),
            "valid": int(len(valid)),
            "invalid": int(len(invalid)),
            "valid_day_rule": (f"production and irradiance both present for at least "
                               f"{s.valid_day_min_coverage:.0%} of the {s.valid_day_start_hour:02d}:00-"
                               f"{s.valid_day_end_hour:02d}:00 intervals"),
            "invalid_days": [{"date": str(d), "coverage_pct": round(float(r.coverage) * 100, 1), "reason": r.reason}
                             for d, r in invalid.iterrows()],
            "valid_days_with_zero_production": [
                str(d) for d, r in valid.iterrows() if r.actual_kwh_per_kwp < 0.05],
            "daily_kwh_per_kwp_valid_days": {
                k: round(float(v), 3) for k, v in valid["actual_kwh_per_kwp"].describe().items()},
        },
        "months": _month_summary(days),
        "settings": asdict(s),
        "outputs": {"prepared": prepared_path.name, "baseline": baseline_path.name},
    }

    prepared_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    csv = prepared.reset_index()
    csv["ts_local"] = csv["ts_local"].dt.strftime("%Y-%m-%d %H:%M:%S")
    csv["day_valid"] = csv["day_valid"].astype(int)
    csv[list(PREPARED_COLUMNS)].to_csv(prepared_path, index=False, float_format="%.6g", lineterminator="\n")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    baseline_path.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")

    if sha256_file(dataset) != before:
        raise PreparationError("The original dataset changed while it was being read.")
    return {"report": report, "baseline": baseline}


def main(argv: list[str] | None = None) -> int:
    from app.core.config import load_config

    parser = argparse.ArgumentParser(description="Clean and prepare the real energy dataset (spec §5.2).")
    parser.add_argument("--config", help="config.yaml path (default: SOLARGUARD_CONFIG or config/config.yaml)")
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    s = PrepSettings.from_config(cfg.raw)
    try:
        result = prepare(cfg.path("energy_dataset"), cfg.path("energy_prepared"), cfg.path("energy_data_report"),
                         cfg.path("energy_baseline"), s, cfg.path("energy_source_info"))
    except PreparationError as exc:
        print(f"STOPPED: {exc}", file=sys.stderr)
        return 2
    r, b = result["report"], result["baseline"]
    print(f"Prepared {r['days']['total']} days ({r['days']['valid']} valid, {r['days']['invalid']} invalid).")
    print(f"Rated capacity: {r['cleaning']['rated_capacity_kw']:.1f} kW ({r['cleaning']['rated_capacity_method']}).")
    t = b["metrics"]["test"]
    print(f"Interim expected-energy baseline, test days: R2 {t['r2']:.3f}, daily error {t['daily_mape_pct']:.1f}%.")
    print(f"Wrote {cfg.path('energy_prepared')}, {cfg.path('energy_data_report')}, {cfg.path('energy_baseline')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
