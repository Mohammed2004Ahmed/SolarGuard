"""GET /api/alerts and DELETE /api/alerts/{id} (spec §7, §9.5, §15.1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.db.models import User
from app.services.alerts_service import AlertNotFound, delete_alert, list_alerts

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("")
def get_alerts(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return list_alerts(db, request.app.state.data_source)


@router.delete("/{alert_id}")
def remove_alert(
    alert_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    try:
        count = delete_alert(db, request.app.state.data_source, user, alert_id)
    except AlertNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"deleted": alert_id, "active_count": count}
