"""GET /energy/last7days (spec §7, §9.3, A3).

The page always shows the last 7 closed days: local dates today-7 .. today-1 (Asia/Amman), today excluded.
Values are raw numbers in kWh (per-kWp values x current capacity); the frontend formats them (spec §11).
The response shape is the same for demo and real data (spec §5.7 guarantee 2).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.clock import iso_utc, local_date
from app.core.config import AppConfig
from app.db.models import SystemSettings
from app.services.data_source import DataNotAvailable, DataSource

log = logging.getLogger(__name__)

WINDOW_DAYS = 7
GENERIC_ERROR = "Data could not be loaded."


def window_for(today: date) -> tuple[date, date]:
    """A3: the last 7 closed days, today excluded."""
    return today - timedelta(days=WINDOW_DAYS), today - timedelta(days=1)


def summarise(expected: float, actual: float) -> dict[str, Any]:
    """Totals and difference. difference = expected - actual (positive = actual is lower).
    direction drives the banner's second line: "in_line" when the percentage rounds to 0.0 (spec §9.3:
    "in line with expected when the drop is 0", shown with one decimal)."""
    difference = expected - actual
    pct = difference / expected * 100.0 if expected > 0 else None
    if pct is None or round(abs(pct), 1) == 0.0:
        direction = "in_line"
    elif difference > 0:
        direction = "lower"
    else:
        direction = "higher"
    return {
        "expected_kwh": expected,
        "actual_kwh": actual,
        "difference_kwh": difference,
        "difference_pct": pct,
        "direction": direction,
    }


def build_last7days(
    db: Session, cfg: AppConfig, source: DataSource, settings: SystemSettings, now_utc: datetime
) -> dict[str, Any]:
    today = local_date(now_utc, cfg.timezone)
    start, end = window_for(today)
    capacity = settings.capacity_kwp
    dates = [start + timedelta(days=i) for i in range(WINDOW_DAYS)]

    result: dict[str, Any] = {
        "data_source": source.name,
        "is_demo": source.is_demo,
        "generated_at": iso_utc(now_utc),
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "settings": {"panel_count": settings.panel_count, "capacity_kwp": capacity},
        "days": [{"date": d.isoformat(), "expected_kwh": None, "actual_kwh": None} for d in dates],
        "summary": None,
        "status": None,
        "error": None,
        # Session 16: today so far, computed exactly like the Dashboard's Today's Production card (the same function
        # and the same panel conditions), so both pages show the same current expected energy. The 7-day totals
        # above stay the closed days (A3).
        "today": None,
    }

    try:
        source.prepare(db, now_utc)
        by_day = {d.day: d for d in source.daily_energy(db, start, end, now_utc)}
        now_day = source.daily_energy(db, today, today, now_utc)
        result["today"] = {
            "date": today.isoformat(),
            "expected_kwh": now_day[0].expected_kwh_per_kwp * capacity if now_day else 0.0,
            "actual_kwh": now_day[0].actual_kwh_per_kwp * capacity if now_day else 0.0,
        }
    except DataNotAvailable as exc:
        result["error"] = str(exc)
        return result
    except Exception:  # noqa: BLE001 - the page shows its own message instead of failing
        log.exception("Energy Monitoring data failed")
        db.rollback()
        result["error"] = GENERIC_ERROR
        return result

    if not by_day:
        return result  # frontend: N/A cards, empty chart, "No energy data available yet."

    total_expected = 0.0
    total_actual = 0.0
    for row in result["days"]:
        d = by_day.get(date.fromisoformat(row["date"]))
        if d is None:
            continue  # a day without readings stays null (shown as a gap, never as 0)
        row["expected_kwh"] = d.expected_kwh_per_kwp * capacity
        row["actual_kwh"] = d.actual_kwh_per_kwp * capacity
        total_expected += row["expected_kwh"]
        total_actual += row["actual_kwh"]

    result["summary"] = summarise(total_expected, total_actual)
    try:
        result["status"] = source.energy_status_last_7_days(db, now_utc)
    except DataNotAvailable as exc:
        result["error"] = str(exc)
    return result


def build_panels_today(
    db: Session, cfg: AppConfig, source: DataSource, settings: SystemSettings, now_utc: datetime
) -> dict[str, Any]:
    """Today's expected energy (so far) split into the N panels, each with its own condition (Session 14; per panel
    since Session 16, app.services.panel_condition). The parts add up to the Dashboard's total; actual energy is the
    measured total (a per-panel actual value does not exist in the data)."""
    from app.services.panel_condition import load_timeline, panel_breakdown

    today = local_date(now_utc, cfg.timezone)
    result: dict[str, Any] = {"data_source": source.name, "generated_at": iso_utc(now_utc), "date": today.isoformat(),
                              "breakdown": None, "actual_total_kwh": None, "error": None}
    try:
        source.prepare(db, now_utc)
        days = source.daily_energy(db, today, today, now_utc)
        baseline = source._stored_daily_energy(db, today, today, now_utc)  # without any panel condition
    except DataNotAvailable as exc:
        result["error"] = str(exc)
        return result
    except Exception:  # noqa: BLE001
        log.exception("Panel energy failed")
        db.rollback()
        result["error"] = GENERIC_ERROR
        return result
    expected = days[0].expected_kwh_per_kwp * settings.capacity_kwp if days else 0.0
    original = baseline[0].expected_kwh_per_kwp * settings.capacity_kwp if baseline else 0.0
    result["actual_total_kwh"] = days[0].actual_kwh_per_kwp * settings.capacity_kwp if days else 0.0
    timeline = load_timeline(db, source.inspection_filter(), settings.panel_count)
    result["breakdown"] = panel_breakdown(original, timeline, today)
    result["expected_total_kwh"] = expected  # the Dashboard's value; equals the sum of the panels
    return result
