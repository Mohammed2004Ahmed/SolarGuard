"""Seasonal source-day mapping, the expected-energy estimator and the drop/status rules (Session 7)."""

from datetime import date

import pytest

from app.energy_data.estimator import EstimatorNotAvailable, IrradianceBaselineEstimator
from app.energy_data.replay import seasonal_month_day, source_day_for
from app.engine.status import (
    ThresholdError, band_for_drop, check_thresholds, effective_low, energy_status, image_status, overall_status,
)


@pytest.mark.parametrize("target,expected", [
    ("2026-12-15", (6, 15)),   # Jordan winter -> source winter
    ("2027-01-10", (7, 10)),
    ("2027-02-28", (8, 28)),
    ("2028-02-29", (8, 29)),
    ("2027-06-21", (12, 21)),  # Jordan summer -> source summer
    ("2027-08-31", (2, 28)),   # day capped at the source month's last day
    ("2027-03-31", (9, 30)),
])
def test_six_month_seasonal_shift(target, expected):
    assert seasonal_month_day(date.fromisoformat(target), 6) == expected


def test_no_shift_keeps_month_and_day_and_29_february():
    assert seasonal_month_day(date(2027, 12, 15), 0) == (12, 15)
    assert seasonal_month_day(date(2028, 2, 29), 0) == (2, 28)


def test_source_day_most_recent_year_and_nearest_valid():
    valid = [date(2025, 1, 1), date(2026, 1, 1), date(2025, 6, 10), date(2025, 6, 14), date(2025, 12, 30)]
    assert source_day_for(date(2026, 7, 1), valid, 6) == date(2026, 1, 1)    # Jan 1 exists twice
    assert source_day_for(date(2026, 12, 12), valid, 6) == date(2025, 6, 14)  # Jun 12: tie 10/14 -> more recent
    assert source_day_for(date(2026, 12, 11), valid, 6) == date(2025, 6, 10)  # Jun 11: nearest is Jun 10
    assert source_day_for(date(2027, 6, 30), valid, 6) == date(2025, 12, 30)  # Dec 30 exists
    assert source_day_for(date(2027, 7, 2), valid, 6) == date(2026, 1, 1)     # Jan 2 -> across the year end


def test_estimator_expected_values(tmp_path):
    est = IrradianceBaselineEstimator({"ghi": 0.5, "pyranometer": 0.4}, 10.0, 7.5)
    assert est.expected_kwh_per_kwp(800.0, "ghi", 30.0, 5 / 60) == pytest.approx(0.8 * 0.5 * 5 / 60)
    assert est.expected_kwh_per_kwp(800.0, "pyranometer", None, 5 / 60) == pytest.approx(0.8 * 0.4 * 5 / 60)
    assert est.expected_kwh_per_kwp(5.0, "ghi", None, 5 / 60) == 0.0       # below daylight: 0
    assert est.expected_kwh_per_kwp(None, "", None, 5 / 60) is None        # missing irradiance: no guess
    with pytest.raises(EstimatorNotAvailable):
        IrradianceBaselineEstimator.from_file(tmp_path / "missing.json")
    with pytest.raises(EstimatorNotAvailable):
        IrradianceBaselineEstimator({"ghi": 5.0}, 10.0, None)


@pytest.mark.parametrize("drop,band", [
    (None, None), (0.0, None), (9.99, None), (10.0, "Low"), (24.99, "Low"), (25.0, "Medium"),
    (39.99, "Medium"), (40.0, "High"), (100.0, "High"),
])
def test_drop_bands(drop, band):
    assert band_for_drop(drop, 10, 25, 40) == band


def test_effective_low_and_threshold_check():
    assert effective_low(10, 7.5) == 10
    assert effective_low(10, 15.0) == 15.0
    assert effective_low(10, None) == 10
    check_thresholds(15, 25, 40)
    with pytest.raises(ThresholdError):
        check_thresholds(25, 25, 40)


def test_statuses():
    assert energy_status([]) == "Normal"
    assert energy_status([None, "Low"]) == "Normal"
    assert energy_status([None, "Medium", "Low"]) == "Warning"
    assert energy_status(["High", "Medium"]) == "Critical"
    assert image_status([]) == "Normal"
    assert image_status(["Clean", "Dusty"]) == "Warning"
    assert image_status(["Bird Droppings", "Electrical Fault"]) == "Critical"
    assert overall_status("Normal", "Warning") == "Warning"
    assert overall_status("Critical", "Normal") == "Critical"
