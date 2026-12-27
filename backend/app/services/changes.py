"""GET /changes support (spec §6 change_version, §15.2 doughnut freshness)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.db.meta import bump_change_version, get_change_version, get_meta, set_meta
from app.services.data_source import DataSource

META_STATS_MTIME = "dataset_stats_mtime"


def _stats_marker(path: Path) -> str:
    return str(path.stat().st_mtime_ns) if path.exists() else "missing"


def sync_dataset_stats_marker(db: Session, stats_path: Path) -> bool:
    """Bump change_version when models/dataset_stats.json appeared, disappeared or changed."""
    marker = _stats_marker(stats_path)
    if get_meta(db, META_STATS_MTIME) == marker:
        return False
    set_meta(db, META_STATS_MTIME, marker)
    bump_change_version(db)
    return True


def current_version(db: Session, source: DataSource, stats_path: Path, now_utc: datetime) -> int:
    source.prepare(db, now_utc)  # new demo readings (time passing) also count as a change
    if sync_dataset_stats_marker(db, stats_path):
        db.commit()
    return get_change_version(db)
