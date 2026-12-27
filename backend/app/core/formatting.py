"""Backend number/date formatting (spec §11), used by the PDF. It mirrors frontend/src/utils/format.js and is
unit-tested with the same cases (tests/test_formatting.py), so the screen and the PDF always show the same text."""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from app.core.clock import ensure_utc

NA = "N/A"
_MONTHS_SHORT = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MONTHS_LONG = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December")


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf"))


def _fixed(value: float, digits: int) -> str:
    """Thousands separator and a fixed number of decimals, rounded like the browser (exact decimal value of the
    double, ties away from zero, like toFixed and Intl). Tiny negatives never show as "-0.00"."""
    q = Decimal(1).scaleb(-digits)
    d = Decimal(value).quantize(q, rounding=ROUND_HALF_UP)
    if d == 0:
        d = abs(d)
    return f"{d:,.{digits}f}"


def rounded2(value: float) -> float:
    return float(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def fmt_one_decimal(value: float) -> str:
    """One decimal place, e.g. 14.33 -> "14.3", 12.5 -> "12.5"."""
    return f"{value:.1f}"


def fmt_kwh(v) -> str:
    """Energy: "12,500.00 kWh"."""
    return f"{_fixed(v, 2)} kWh" if _is_number(v) else NA


def fmt_signed_kwh(v) -> str:
    """Production difference actual - expected: "+2.64 kWh", "0.00 kWh", "-1.23 kWh"."""
    if not _is_number(v):
        return NA
    r = rounded2(v)
    if r == 0:
        return f"{_fixed(0, 2)} kWh"
    return f"{'+' if r > 0 else '-'}{_fixed(abs(v), 2)} kWh"


def difference_direction(v) -> str:
    """"up" for a difference that rounds to 0.00 or more, "down" below."""
    return "down" if _is_number(v) and rounded2(v) < 0 else "up"


def fmt_jod(v) -> str:
    return f"{_fixed(v, 2)} JOD" if _is_number(v) else NA


def fmt_loss_jod(v) -> str:
    """Financial loss: two decimals, never negative, no forced minimum ("0.00 JOD")."""
    return fmt_jod(max(v, 0.0)) if _is_number(v) else NA


def fmt_pct(v) -> str:
    """Percentages and performance drop: "14.3%"."""
    return f"{_fixed(v, 1)}%" if _is_number(v) else NA


def fmt_signed_pct(v) -> str:
    """Performance change: "+7.7%", "0.0%", "-3.2%"."""
    if not _is_number(v):
        return NA
    r = float(Decimal(v).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    if r == 0:
        return "0.0%"
    return f"{'+' if r > 0 else '-'}{_fixed(abs(v), 1)}%"


def fmt_count(v) -> str:
    """Counts: whole numbers, "1,234"."""
    return f"{round(v):,}" if _is_number(v) else NA


def fmt_date_short(d: date | datetime) -> str:
    """date(2026, 11, 16) -> "Nov 16, 2026" (no leading zero on the day)."""
    return f"{_MONTHS_SHORT[d.month - 1]} {d.day}, {d.year}"


def fmt_long_date(d: date | str | None) -> str:
    """Report periods: "October 27, 2026"."""
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d)
        except ValueError:
            return NA
    if d is None:
        return NA
    return f"{_MONTHS_LONG[d.month - 1]} {d.day}, {d.year}"


def fmt_time(dt: datetime) -> str:
    """12-hour time with leading zero: "02:30 PM"."""
    return dt.strftime("%I:%M %p")


def fmt_local_datetime(dt_utc: datetime, tz: ZoneInfo) -> tuple[str, str]:
    """A UTC timestamp as ("Dec 10, 2026", "10:26 AM") in the app time zone (Asia/Amman)."""
    local = ensure_utc(dt_utc).astimezone(tz)
    return fmt_date_short(local), fmt_time(local)
