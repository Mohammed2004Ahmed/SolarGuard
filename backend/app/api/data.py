"""GET /api/changes and GET /api/dashboard (spec §7)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_current_user, get_db, get_now
from app.core.config import AppConfig
from app.db.models import User
from app.services.changes import current_version
from app.services.dashboard import build_dashboard
from app.services.settings_service import get_settings_row

router = APIRouter(tags=["data"])


@router.get("/changes")
def changes(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    # poll_seconds tells the browser how often to ask (config.yaml, spec §10 / D11, C106).
    return {
        "version": current_version(db, request.app.state.data_source, cfg.path("dataset_stats"), now),
        "poll_seconds": int(cfg.raw["poll_seconds"]),
    }


@router.get("/dashboard")
def dashboard(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    settings = get_settings_row(db, cfg, user.id, now)
    return build_dashboard(db, cfg, request.app.state.data_source, settings, now, request.app.state.weather)
