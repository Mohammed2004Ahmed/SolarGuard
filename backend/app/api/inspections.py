"""POST /api/inspections/analyze (spec §7, §9.4); POST /api/inspections/{id}/confirm-fault (Session 15)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_current_user, get_db, get_now
from app.core import texts
from app.core.config import AppConfig
from app.db.models import User
from app.services.alerts_service import active_count
from app.services.classifier import ClassificationFailed
from app.services.inspections import (
    FaultConfirmationRejected, InvalidUpload, action_threshold, analyze, confirm_fault, outcome_dict,
)
from app.services.settings_service import get_settings_row
from app.services.photo_assessment import PhotoRejected

router = APIRouter(prefix="/inspections", tags=["inspections"])


@router.post("/analyze")
async def analyze_image(
    request: Request,
    file: UploadFile | None = File(None),
    request_id: str | None = Form(None),
    panel_number: int | None = Form(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    classifier = request.app.state.image_classifier
    if classifier is None:
        raise HTTPException(status_code=503, detail=texts.MSG_MODEL_NOT_AVAILABLE)
    limit = int(cfg.upload_max_mb * 1024 * 1024)
    data = await file.read(limit + 1) if file is not None else b""  # never reads more than the limit + 1 byte
    try:
        outcome = analyze(
            db, classifier, user, file.filename if file is not None else "", data, request_id,
            cfg.upload_max_mb, now, cfg, request.app.state.photo_reference,
            panel_number=panel_number, panel_count=get_settings_row(db, cfg, user.id, now).panel_count,
        )
    except (InvalidUpload, PhotoRejected) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ClassificationFailed as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return outcome_dict(outcome, active_count(db, request.app.state.data_source), action_threshold(cfg))


@router.post("/{inspection_id}/confirm-fault")
def confirm_electrical_fault(
    inspection_id: int,
    panel_stopped: bool = Body(False, embed=True),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    """An Electrical Fault confirmed independently (not by the photo), with the panel stopped: from today its
    expected energy is 0 kWh. Only for the current valid analysis; body {"panel_stopped": true}."""
    try:
        return confirm_fault(db, cfg, user, inspection_id, panel_stopped, now)
    except FaultConfirmationRejected as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
