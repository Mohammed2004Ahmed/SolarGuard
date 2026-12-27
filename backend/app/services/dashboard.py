"""GET /dashboard: all Dashboard card data in one response (spec §7, §9.2).

Each card is computed in isolation: a failing card returns {"data": null, "error": "<message>"} and
never breaks the others. Values are raw numbers; the frontend formats them (spec §11).
The response shape is the same for demo and real data (spec §5.7 guarantee 2).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.core import texts
from app.core.clock import iso_utc, local_date
from app.core.config import AppConfig
from app.db.models import SystemSettings
from app.services.calculations import daily_loss_jod, period_loss_jod
from app.services.data_source import DataNotAvailable, DataSource

log = logging.getLogger(__name__)

GENERIC_CARD_ERROR = "Data could not be loaded."


def _card(fn: Callable[[], Any]) -> dict[str, Any]:
    try:
        return {"data": fn(), "error": None}
    except DataNotAvailable as exc:
        return {"data": None, "error": str(exc)}
    except Exception:  # noqa: BLE001 - card isolation (spec §9.2)
        log.exception("Dashboard card failed")
        return {"data": None, "error": GENERIC_CARD_ERROR}


def read_dataset_stats(path: Path) -> dict[str, Any] | None:
    """Panel Condition Distribution from models/dataset_stats.json (training images only, spec §9.2).
    Expected form: {"counts": {"Clean": 25, ...}}. Missing/empty file -> None (empty-state message)."""
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    counts_raw = raw.get("counts") or {}
    counts = {cls: int(counts_raw.get(cls, 0)) for cls in texts.CLASS_NAMES}
    total = sum(counts.values())
    if total <= 0:
        return None
    return {
        "total": total,
        "classes": [
            {"class_name": cls, "count": counts[cls], "percent": counts[cls] / total * 100.0}
            for cls in texts.CLASS_NAMES
        ],
    }


def build_dashboard(
    db: Session, cfg: AppConfig, source: DataSource, settings: SystemSettings, now_utc: datetime, weather=None,
) -> dict[str, Any]:
    tz = cfg.timezone
    today = local_date(now_utc, tz)
    month_start = today.replace(day=1)
    capacity = settings.capacity_kwp
    tariff = cfg.tariffs[settings.tariff_type]
    is_demo = source.is_demo

    try:
        source.prepare(db, now_utc)
    except Exception:  # noqa: BLE001 - cards below report their own failure
        log.exception("Data source preparation failed")
        db.rollback()

    def today_kwh() -> tuple[float, float]:
        days = source.daily_energy(db, today, today, now_utc)
        if not days:
            return 0.0, 0.0
        d = days[0]
        return d.expected_kwh_per_kwp * capacity, d.actual_kwh_per_kwp * capacity

    def system_status() -> dict[str, Any]:
        """Session 14: the weather status only (Normal / Clear, Cloudy, Rainy; app.weather.service). The energy and
        image statuses with Critical stay in Energy Monitoring, Alerts and Reports. Weather changes no value."""
        if weather is None:
            return {"kind": "unavailable", "status": None, "location": settings.location}
        return weather.status(db, now_utc)

    def today_production() -> dict[str, Any]:
        expected, actual = today_kwh()
        return {"expected_kwh": expected, "actual_kwh": actual, "is_demo": is_demo}

    def today_financial_loss() -> dict[str, Any]:
        """Today's Production Performance card (approved change, Session 8 review): the production difference
        actual - expected (kWh, today so far; positive = more than expected) and today's financial loss,
        max(0, expected - actual) x tariff (never negative)."""
        expected, actual = today_kwh()
        return {
            "expected_kwh": expected,
            "actual_kwh": actual,
            "difference_kwh": actual - expected,
            "loss_jod": daily_loss_jod(expected, actual, tariff),
            "tariff_type": settings.tariff_type,
            "is_demo": is_demo,
        }

    def monthly_summary() -> dict[str, Any]:
        days = source.daily_energy(db, month_start, today, now_utc)
        pairs = [(d.expected_kwh_per_kwp * capacity, d.actual_kwh_per_kwp * capacity) for d in days]
        return {
            "month": month_start.strftime("%Y-%m"),
            "monthly_production_kwh": sum(a for _, a in pairs),
            "monthly_financial_loss_jod": period_loss_jod(pairs, tariff),
            "is_demo": is_demo,
        }

    def latest_alert() -> dict[str, Any] | None:
        a = source.latest_alert(db)
        if a is None:
            return None  # frontend shows "No active alerts."
        return {
            "id": a.id, "source": a.source, "priority": a.priority, "title": a.title,
            "description": a.description, "created_at": iso_utc(a.created_at), "is_demo": a.is_demo,
        }

    def panel_condition_distribution() -> dict[str, Any] | None:
        # Training-image statistics are a file written from the photo folders / training step, not demo data.
        return read_dataset_stats(cfg.path("dataset_stats"))

    return {
        "data_source": source.name,
        "is_demo": is_demo,
        "generated_at": iso_utc(now_utc),
        "settings": {"panel_count": settings.panel_count, "capacity_kwp": capacity, "tariff_type": settings.tariff_type},
        "cards": {
            "system_status": _card(system_status),
            "today_production": _card(today_production),
            "today_financial_loss": _card(today_financial_loss),
            "monthly_summary": _card(monthly_summary),
            "latest_alert": _card(latest_alert),
            "panel_condition_distribution": _card(panel_condition_distribution),
        },
    }
