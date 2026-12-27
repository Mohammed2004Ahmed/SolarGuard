"""Small additive schema updates for databases created by earlier sessions (spec §6: migrations optional).

`create_all` creates missing tables but never adds columns to existing ones. Each step here is
idempotent and only ADDS (a nullable column, an index): no data is changed, deleted or recreated.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import Engine, text

log = logging.getLogger(__name__)


def _columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}


def add_inspection_request_id(engine: Engine) -> bool:
    """Session 4: inspections.request_id (client-generated id of an analyze request, duplicate protection,
    spec §5.6), unique when present. Returns True if the column was added."""
    with engine.begin() as conn:
        if "inspections" not in {r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}:
            return False  # a new database: create_all builds the full table
        added = False
        if "request_id" not in _columns(conn, "inspections"):
            conn.execute(text("ALTER TABLE inspections ADD COLUMN request_id VARCHAR(64)"))
            added = True
            log.info("Database updated: added inspections.request_id")
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_inspections_request_id ON inspections (request_id)"))
        return added


def add_fault_confirmation(engine: Engine) -> list[str]:
    """Session 15: panel_assessments.fault_confirmed_at / fault_confirmed_on (nullable). Returns the added columns."""
    added = []
    with engine.begin() as conn:
        if "panel_assessments" not in _tables(conn):
            return added
        have = _columns(conn, "panel_assessments")
        for col, sql_type in (("fault_confirmed_at", "DATETIME"), ("fault_confirmed_on", "DATE")):
            if col not in have:
                conn.execute(text(f"ALTER TABLE panel_assessments ADD COLUMN {col} {sql_type}"))
                added.append(col)
                log.info("Database updated: added panel_assessments.%s", col)
    return added


# Session 16: nullable columns added to existing tables (table -> [(column, SQL type)]).
SESSION16_COLUMNS = {
    "inspections": [("panel_number", "INTEGER")],
    "alerts": [("panel_number", "INTEGER"), ("resolved_at", "DATETIME")],
}


def add_panel_columns(engine: Engine) -> list[str]:
    """Session 16: inspections.panel_number, alerts.panel_number, alerts.resolved_at (nullable; existing rows keep
    NULL). Returns the added columns as "table.column"."""
    added = []
    with engine.begin() as conn:
        tables = _tables(conn)
        for table, cols in SESSION16_COLUMNS.items():
            if table not in tables:
                continue
            have = _columns(conn, table)
            for col, sql_type in cols:
                if col not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {sql_type}"))
                    added.append(f"{table}.{col}")
                    log.info("Database updated: added %s.%s", table, col)
    return added


def _tables(conn) -> set[str]:
    return {r[0] for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}


def pending_schema_changes(engine: Engine) -> list[str]:
    """What startup would add to an EXISTING database: missing tables (create_all) and missing columns (the steps
    above). Empty for a new, empty database and for an up-to-date one."""
    from app.db.models import Base

    with engine.connect() as conn:
        tables = _tables(conn)
        if not tables:
            return []
        changes = [f"table {t}" for t in Base.metadata.tables if t not in tables]
        if "inspections" in tables and "request_id" not in _columns(conn, "inspections"):
            changes.append("column inspections.request_id")
        if "panel_assessments" in tables:
            have = _columns(conn, "panel_assessments")
            changes += [f"column panel_assessments.{c}" for c in ("fault_confirmed_at", "fault_confirmed_on")
                        if c not in have]
        for table, cols in SESSION16_COLUMNS.items():
            if table in tables:
                have = _columns(conn, table)
                changes += [f"column {table}.{c}" for c, _ in cols if c not in have]
    return changes


def backup_before_schema_change(engine: Engine, database: Path) -> Path | None:
    """Session 15: copies the database (verified: integrity, identical content, restore test) into a `backups`
    folder next to it BEFORE any table or column is added. Nothing is changed if the backup fails."""
    changes = pending_schema_changes(engine)
    if not changes or not Path(database).exists():
        return None
    from app.energy_data.recompute import backup_and_verify

    backup = backup_and_verify(Path(database), Path(database).parent / "backups", "solarguard_before_schema_update")
    log.info("Database backed up to %s before the schema update (%s)", backup, ", ".join(changes))
    return backup


def run_migrations(engine: Engine) -> None:
    add_inspection_request_id(engine)
    add_fault_confirmation(engine)
    add_panel_columns(engine)
