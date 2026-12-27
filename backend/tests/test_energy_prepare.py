"""Preparation of the energy dataset (Session 7, spec §5.2): cleaning rules, validity, units and safety.
All inputs are small synthetic CSV files in the temporary folder; the real dataset is never touched."""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.energy_data.prepare import (
    GHI, POWER, PYR, TEMP, TS, PreparationError, PrepSettings, clean, day_table, frozen_runs, night_production,
    prepare, rated_capacity_kw, sha256_file, snap_to_grid,
)

S = PrepSettings(min_valid_days=5, source_rated_capacity_kw=1820.0)


def synthetic_raw(days: int = 12, start: str = "2025-06-01") -> pd.DataFrame:
    """A plausible plant: irradiance follows a daily sine, power = 1.0 kW per W/m² (max 1000 kW)."""
    ts = pd.date_range(start, periods=days * 288, freq="5min")
    hour = ts.hour + ts.minute / 60
    irr = np.clip(np.sin((hour - 6) / 12 * np.pi), 0, None) * 1000
    rng = np.random.default_rng(7)
    power = irr * 1.0 + rng.normal(0, 3, len(ts)) * (irr > 0)
    power = np.where(irr > 0, power, -0.35)  # small negative night values as in the real file
    return pd.DataFrame({TS: ts.strftime("%Y-%m-%d %H:%M:%S"), POWER: power, GHI: irr, PYR: irr * 0.9, TEMP: 25.0})


def write_raw(tmp_path, df):
    p = tmp_path / "raw.csv"
    df.to_csv(p, index=False)
    return p


def load_grid(tmp_path, df):
    from app.energy_data.prepare import load_raw
    return snap_to_grid(load_raw(write_raw(tmp_path, df)), S)


def test_units_kw_to_kwh_per_kwp(tmp_path):
    df = synthetic_raw(1)
    df.loc[150, POWER] = 1820.0  # one interval at exactly the rated power
    grid, _ = load_grid(tmp_path, df)
    prepared, counts = clean(grid, S)
    row = prepared.iloc[150]
    assert row["actual_kwh_per_kwp"] == pytest.approx(1820.0 / 1820.0 * 5 / 60)  # kW / kWp x hours
    assert row["actual_kwh_per_kwp"] * 11.0 == pytest.approx(11.0 * 5 / 60)       # 11 kWp: kW x 5 min = kWh
    assert counts["rated_capacity_kw"] == 1820.0


def test_off_grid_rows_are_merged_and_gaps_flagged(tmp_path):
    df = synthetic_raw(2)
    extra = df.iloc[[100]].copy()
    extra[TS] = "2025-06-01 08:20:01"           # an empty row one second after an on-grid row
    extra[[POWER, GHI, PYR, TEMP]] = np.nan
    df = pd.concat([df.drop(index=[300, 301]), extra]).reset_index(drop=True)  # and two missing slots
    grid, stats = load_grid(tmp_path, df)
    assert stats["rows_off_grid"] == 1 and stats["rows_merged_into_an_existing_slot"] == 1
    assert stats["grid_slots_without_row"] == 2 and len(grid) == 2 * 288
    assert grid.loc[pd.Timestamp("2025-06-01 08:20"), POWER] == pytest.approx(df.loc[100, POWER])  # on-grid wins
    prepared, _ = clean(grid, S)
    assert prepared.loc[pd.Timestamp("2025-06-02 01:00"), "quality"].startswith("no_row")
    assert pd.isna(prepared.loc[pd.Timestamp("2025-06-02 01:00"), "power_kw"])  # never filled


def test_frozen_values_identical_or_nearly_identical():
    idx = pd.date_range("2025-06-01 10:00", periods=40, freq="5min")
    real = pd.Series(np.linspace(500, 700, 40), index=idx)          # changes every step: real production
    stuck = pd.Series([892.839] * 15 + list(np.linspace(500, 700, 25)), index=idx)
    jitter = pd.Series([798.05, 798.068, 798.052, 798.067] * 4 + [600.0] * 0 + list(np.linspace(1, 9, 24)), index=idx)
    assert not frozen_runs(real, 12, 1.0, 0.05).any()
    assert frozen_runs(stuck, 12, 1.0, 0.05).sum() == 15
    assert frozen_runs(jitter, 12, 1.0, 0.05).sum() == 16
    assert not frozen_runs(pd.Series([0.0] * 40, index=idx), 12, 1.0, 0.05).any()  # zero at night is not frozen


def test_production_at_night_is_flagged():
    idx = pd.date_range("2025-06-01 20:00", periods=120, freq="5min")
    p = pd.Series(5.0, index=idx)
    flagged = night_production(p, (21, 4), 1.0)
    assert not flagged[idx.hour == 20].any() and flagged[idx.hour == 23].all() and flagged[idx.hour == 2].all()


def test_error_codes_ranges_and_fallback(tmp_path):
    df = synthetic_raw(1)
    df.loc[144, GHI] = 99999.898  # error code as stored (float32)
    df.loc[145, GHI] = 1500.0     # out of range
    df.loc[145, PYR] = 1400.0     # both invalid -> missing
    df.loc[146, TEMP] = 99999.9
    grid, _ = load_grid(tmp_path, df)
    prepared, counts = clean(grid, S)
    assert prepared.iloc[144]["irradiance_source"] == "pyranometer"
    assert prepared.iloc[144]["irradiance_wm2"] == pytest.approx(df.loc[144, PYR])
    assert pd.isna(prepared.iloc[145]["irradiance_wm2"]) and "irradiance_missing" in prepared.iloc[145]["quality"]
    assert pd.isna(prepared.iloc[146]["temperature_c"])
    assert (prepared["power_kw"] >= 0).all()  # small negative night values -> 0
    assert counts["irradiance"]["ghi_error_code_99999_9"] == 1


def test_day_validity_and_genuine_drop_kept(tmp_path):
    df = synthetic_raw(3)
    day2 = df[TS].str.startswith("2025-06-02") & df[TS].str[11:13].astype(int).between(6, 14)
    df.loc[day2, GHI] = np.nan
    df.loc[day2, PYR] = np.nan                       # day 2: irradiance gone for most of the day
    day3 = df[TS].str.startswith("2025-06-03")
    df.loc[day3, POWER] = df.loc[day3, POWER] * 0.3  # day 3: a real production drop, sensors fine
    grid, _ = load_grid(tmp_path, df)
    prepared, _ = clean(grid, S)
    days = day_table(prepared, S)
    assert bool(days.loc[date(2025, 6, 1), "valid"]) and bool(days.loc[date(2025, 6, 3), "valid"])
    assert not days.loc[date(2025, 6, 2), "valid"] and days.loc[date(2025, 6, 2), "reason"] == "irradiance missing"
    assert days.loc[date(2025, 6, 3), "actual_kwh_per_kwp"] < 0.5 * days.loc[date(2025, 6, 1), "actual_kwh_per_kwp"]


def test_rated_capacity_order(tmp_path):
    power = pd.Series([0.0] * 50 + list(range(1, 101)))
    assert rated_capacity_kw(1820.0, None, power) == (1820.0, "configured nameplate rating of the source installation")
    info = tmp_path / "SOURCE.txt"
    info.write_text("Plant rating: 1.8 MW total", encoding="utf-8")
    assert rated_capacity_kw(None, info, power)[0] == pytest.approx(1800.0)
    value, method = rated_capacity_kw(None, tmp_path / "missing.txt", power)
    assert value == pytest.approx(power.quantile(0.99)) and "not a nameplate rating" in method
    with pytest.raises(PreparationError):
        rated_capacity_kw(-5.0, None, power)


def test_prepare_writes_separate_files_and_keeps_original(tmp_path):
    raw = write_raw(tmp_path, synthetic_raw(12))
    before = sha256_file(raw)
    out = tmp_path / "out"
    result = prepare(raw, out / "prepared.csv", out / "report.json", out / "baseline.json", S)
    assert sha256_file(raw) == before
    csv = pd.read_csv(out / "prepared.csv")
    assert len(csv) == 12 * 288 and set(csv["day_valid"]) == {1}
    base = json.loads((out / "baseline.json").read_text(encoding="utf-8"))
    assert base["method"] == "irradiance_baseline" and set(base["performance_factors"]) == {"ghi"}
    # synthetic plant: 1 kW per W/m², rated 1820 kW -> factor = 1/1.82 (energy per kWp per kWh/m²)
    assert base["performance_factors"]["ghi"] == pytest.approx(1 / 1.82, rel=0.01)
    assert base["metrics"]["test"]["daily_mape_pct"] < 2
    assert result["report"]["days"]["valid"] == 12


def test_prepare_refuses_to_overwrite_the_original(tmp_path):
    raw = write_raw(tmp_path, synthetic_raw(12))
    with pytest.raises(PreparationError, match="Refusing"):
        prepare(raw, raw, tmp_path / "r.json", tmp_path / "b.json", S)


def test_too_few_valid_days_stops(tmp_path):
    raw = write_raw(tmp_path, synthetic_raw(3))
    with pytest.raises(PreparationError, match="valid days"):
        prepare(raw, tmp_path / "p.csv", tmp_path / "r.json", tmp_path / "b.json", S)
    assert not (tmp_path / "p.csv").exists()  # nothing written


def test_missing_column_stops(tmp_path):
    raw = write_raw(tmp_path, synthetic_raw(1).drop(columns=[GHI]))
    with pytest.raises(PreparationError, match="missing required columns"):
        prepare(raw, tmp_path / "p.csv", tmp_path / "r.json", tmp_path / "b.json", S)
