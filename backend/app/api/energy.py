"""GET /api/energy/last7days (spec §7, §9.3) and GET /api/energy/panels (Session 14)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_current_user, get_db, get_now
from app.core.config import AppConfig
from app.db.models import User
from app.services.energy import build_last7days, build_panels_today
from app.services.settings_service import get_settings_row

router = APIRouter(prefix="/energy", tags=["energy"])


@router.get("/last7days")
def last7days(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    settings = get_settings_row(db, cfg, user.id, now)
    return build_last7days(db, cfg, request.app.state.data_source, settings, now)


@router.get("/panels")
def panels_today(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    """Session 14: today's expected energy per panel (the inspected panel and the others); they add up to the total
    the Dashboard shows."""
    settings = get_settings_row(db, cfg, user.id, now)
    return build_panels_today(db, cfg, request.app.state.data_source, settings, now)
