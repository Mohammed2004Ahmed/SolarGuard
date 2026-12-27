"""Backend formatting (PDF) uses the same cases as frontend/src/utils/format.test.js (spec §11)."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.core.formatting import (
    difference_direction,
    fmt_count,
    fmt_date_short,
    fmt_jod,
    fmt_kwh,
    fmt_local_datetime,
    fmt_long_date,
    fmt_loss_jod,
    fmt_one_decimal,
    fmt_pct,
    fmt_signed_kwh,
    fmt_signed_pct,
)


def test_energy():
    assert fmt_kwh(12500) == "12,500.00 kWh"
    assert fmt_kwh(21) == "21.00 kWh"
    assert fmt_kwh(18.456) == "18.46 kWh"
    assert fmt_kwh(-0.001) == "0.00 kWh"
    assert fmt_kwh(None) == "N/A"


def test_jod_and_loss():
    assert fmt_jod(0.35) == "0.35 JOD"
    assert fmt_jod(0.3449) == "0.34 JOD"
    assert fmt_jod(1234.5) == "1,234.50 JOD"
    # same cases as the frontend "shown financial loss" test (C71: no forced minimum, never negative)
    assert fmt_loss_jod(0) == "0.00 JOD"
    assert fmt_loss_jod(0.004) == "0.00 JOD"
    assert fmt_loss_jod(0.0099) == "0.01 JOD"
    assert fmt_loss_jod(-0.001) == "0.00 JOD"
    assert fmt_loss_jod(-5) == "0.00 JOD"
    assert fmt_loss_jod(0.016) == "0.02 JOD"
    assert fmt_loss_jod(0.0294940) == "0.03 JOD"
    assert fmt_loss_jod(8.5) == "8.50 JOD"
    assert fmt_loss_jod(1234.5) == "1,234.50 JOD"
    assert fmt_loss_jod(None) == "N/A"


def test_signed_difference_and_direction():
    assert fmt_signed_kwh(2.6432) == "+2.64 kWh"
    assert fmt_signed_kwh(1234.5) == "+1,234.50 kWh"
    assert fmt_signed_kwh(0) == "0.00 kWh"
    assert fmt_signed_kwh(-0.004) == "0.00 kWh"
    assert fmt_signed_kwh(0.004) == "0.00 kWh"
    assert fmt_signed_kwh(-1.2345) == "-1.23 kWh"
    assert fmt_signed_kwh(None) == "N/A"
    assert difference_direction(2) == "up"
    assert difference_direction(0) == "up"
    assert difference_direction(-0.004) == "up"
    assert difference_direction(-0.005) == "down"
    assert difference_direction(-3) == "down"


def test_percent_and_counts():
    assert fmt_pct(14.29) == "14.3%"
    assert fmt_pct(34.24657) == "34.2%"
    assert fmt_pct(0) == "0.0%"
    assert fmt_pct(None) == "N/A"
    assert fmt_signed_pct(7.73) == "+7.7%"
    assert fmt_signed_pct(-15.1) == "-15.1%"
    assert fmt_signed_pct(0.04) == "0.0%"
    assert fmt_signed_pct(-0.04) == "0.0%"
    assert fmt_count(73) == "73"
    assert fmt_count(1234) == "1,234"
    assert fmt_count(None) == "N/A"
    assert fmt_one_decimal(14.33) == "14.3"


def test_dates():
    assert fmt_date_short(date(2026, 11, 16)) == "Nov 16, 2026"
    assert fmt_long_date("2026-10-27") == "October 27, 2026"
    assert fmt_long_date(date(2026, 12, 7)) == "December 7, 2026"
    assert fmt_long_date("bad") == "N/A"
    assert fmt_local_datetime(datetime(2026, 12, 7, 11, 30, tzinfo=timezone.utc), ZoneInfo("Asia/Amman")) == ("Dec 7, 2026", "02:30 PM")
    assert fmt_local_datetime(datetime(2026, 12, 9, 21, 5, tzinfo=timezone.utc), ZoneInfo("Asia/Amman")) == ("Dec 10, 2026", "12:05 AM")
