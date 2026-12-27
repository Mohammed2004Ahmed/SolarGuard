"""Alerts list, count and deletion (spec §7, §9.5, §15.1)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core import texts
from app.core.clock import iso_utc
from app.db.meta import bump_change_version
from app.db.models import Alert, User
from app.services.data_source import AlertRecord, DataNotAvailable, DataSource


class AlertNotFound(Exception):
    pass


def alert_dict(a: AlertRecord) -> dict[str, Any]:
    return {
        "id": a.id, "source": a.source, "priority": a.priority, "title": a.title, "description": a.description,
        "recommendation": a.recommendation, "created_at": iso_utc(a.created_at), "is_demo": a.is_demo,
    }


def list_alerts(db: Session, source: DataSource) -> dict[str, Any]:
    """{alerts: newest first, active_count, error}. The count is the number of stored alerts listed."""
    try:
        alerts = source.list_alerts(db)
    except DataNotAvailable as exc:
        return {"alerts": [], "active_count": None, "error": str(exc)}
    return {"alerts": [alert_dict(a) for a in alerts], "active_count": len(alerts), "error": None}


def active_count(db: Session, source: DataSource) -> int | None:
    try:
        return len(source.list_alerts(db))
    except DataNotAvailable:
        return None


def delete_alert(db: Session, source: DataSource, user: User, alert_id: str) -> int | None:
    """Delete one alert of the current user (spec §15.1). Returns the new active count."""
    row = db.get(Alert, alert_id)
    if row is None or row.user_id != user.id:
        raise AlertNotFound(texts.MSG_ALERT_NOT_FOUND)
    db.delete(row)
    bump_change_version(db)
    db.commit()
    return active_count(db, source)
