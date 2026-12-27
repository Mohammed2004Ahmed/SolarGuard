"""Key/value helpers for the meta table, including change_version (spec §6)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import Meta

CHANGE_VERSION = "change_version"


def get_meta(db: Session, key: str) -> str | None:
    row = db.get(Meta, key)
    return row.value if row else None


def set_meta(db: Session, key: str, value: str) -> None:
    row = db.get(Meta, key)
    if row is None:
        db.add(Meta(key=key, value=value))
        db.flush()  # make the new row visible to db.get() in the same transaction (autoflush is off)
    else:
        row.value = value


def get_change_version(db: Session) -> int:
    value = get_meta(db, CHANGE_VERSION)
    return int(value) if value is not None else 0


def bump_change_version(db: Session) -> int:
    """Increment change_version inside the caller's transaction (committed by the caller)."""
    new = get_change_version(db) + 1
    set_meta(db, CHANGE_VERSION, str(new))
    return new
