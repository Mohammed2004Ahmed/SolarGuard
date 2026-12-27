"""System settings read/update (spec §7, §9.7). Capacity is always computed on the server.

Session 16: every save restores the original expected energy (a ConditionReset row, app.services.panel_condition):
the image-derived conditions of all panels stop counting from that moment; the analyses and alerts stay stored."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.clock import iso_utc, local_date, to_naive_utc
from app.core.config import AppConfig
from app.db.meta import bump_change_version
from app.db.models import ConditionReset, SystemSettings
from app.services.calculations import capacity_kwp, validate_system_settings


def default_settings(cfg: AppConfig, user_id: int, now_utc: datetime) -> SystemSettings:
    return SystemSettings(
        user_id=user_id,
        panel_count=cfg.panel_count_default,
        capacity_kwp=capacity_kwp(cfg.panel_count_default, cfg.panel_watts),
        location=cfg.default_location,
        tariff_type=cfg.default_tariff_type,
        updated_at=to_naive_utc(now_utc),
    )


def get_settings_row(db: Session, cfg: AppConfig, user_id: int, now_utc: datetime) -> SystemSettings:
    row = db.get(SystemSettings, user_id)
    if row is None:  # defensive: normally seeded at startup
        row = default_settings(cfg, user_id, now_utc)
        db.add(row)
        db.commit()
    return row


def settings_to_dict(row: SystemSettings, cfg: AppConfig) -> dict[str, Any]:
    return {
        "panel_count": row.panel_count,
        "capacity_kwp": row.capacity_kwp,
        "location": row.location,
        "tariff_type": row.tariff_type,
        "updated_at": iso_utc(row.updated_at),
        "options": {
            "panel_count_min": cfg.panel_count_min,
            "panel_count_max": cfg.panel_count_max,
            "panel_watts": cfg.panel_watts,
            "locations": cfg.locations,
            "tariff_types": list(cfg.tariffs),
        },
    }


def update_settings(db: Session, cfg: AppConfig, user_id: int, payload: Any, now_utc: datetime) -> SystemSettings:
    """Validate (raises ValidationFailed), store, and bump change_version."""
    data = validate_system_settings(
        payload,
        panel_min=cfg.panel_count_min,
        panel_max=cfg.panel_count_max,
        locations=cfg.locations,
        tariff_types=list(cfg.tariffs),
    )
    row = get_settings_row(db, cfg, user_id, now_utc)
    row.panel_count = data.panel_count
    row.capacity_kwp = capacity_kwp(data.panel_count, cfg.panel_watts)
    row.location = data.location
    row.tariff_type = data.tariff_type
    row.updated_at = to_naive_utc(now_utc)
    # unchanged or changed settings alike: expected energy starts again from the (new) original baseline
    db.add(ConditionReset(user_id=user_id, created_at=to_naive_utc(now_utc),
                          local_date=local_date(now_utc, cfg.timezone)))
    bump_change_version(db)
    db.commit()
    return row
