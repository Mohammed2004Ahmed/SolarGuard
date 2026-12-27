"""Reports API (spec §7, §9.6, Session 8).

POST /api/reports/generate  body {period: 30 | 60 | 90} or {from, to}; validates, builds, stores a snapshot.
GET  /api/reports/{snapshot_id}/pdf  renders the stored snapshot only (never recalculates).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_current_user, get_db, get_now
from app.core import texts
from app.core.config import AppConfig
from app.db.models import User
from app.services.pdf_report import render_report_pdf
from app.services.reports import (
    ReportRequestInvalid,
    SnapshotExpired,
    SnapshotNotFound,
    generate_report,
    load_snapshot,
    pdf_filename,
)
from app.services.settings_service import get_settings_row

log = logging.getLogger(__name__)

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post("/generate")
def generate(
    request: Request,
    body: Any = Body(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    settings = get_settings_row(db, cfg, user.id, now)
    try:
        return generate_report(db, cfg, request.app.state.data_source, settings, now, body, user.id)
    except ReportRequestInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/{snapshot_id}/pdf")
def download_pdf(
    snapshot_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> Response:
    try:
        report = load_snapshot(db, cfg, snapshot_id, user.id, now)
    except SnapshotNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except SnapshotExpired as exc:
        raise HTTPException(status_code=410, detail=str(exc))
    try:
        pdf = render_report_pdf(report, cfg.timezone)
    except Exception:  # noqa: BLE001 - the user sees the PDF failure message, no partial file
        log.exception("PDF rendering failed for snapshot %s", snapshot_id)
        raise HTTPException(status_code=500, detail=texts.MSG_PDF_FAILED)
    name = pdf_filename(report)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )
