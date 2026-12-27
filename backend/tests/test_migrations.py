"""Additive migration for databases created before Session 4 (inspections.request_id)."""

import sqlite3

from sqlalchemy import create_engine

from app.db.migrations import add_inspection_request_id

OLD_SCHEMA = """
CREATE TABLE inspections (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, class VARCHAR(32) NOT NULL,
  confidence FLOAT NOT NULL, created_at DATETIME NOT NULL, is_demo BOOLEAN NOT NULL);
INSERT INTO inspections VALUES (1, 1, 'Dusty', 92.0, '2026-12-01 10:00:00', 1);
INSERT INTO inspections VALUES (2, 1, 'Clean', 92.0, '2026-12-02 10:00:00', 1);
"""


def test_adds_column_and_keeps_rows(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(OLD_SCHEMA)
    con.close()
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    assert add_inspection_request_id(engine) is True
    assert add_inspection_request_id(engine) is False  # idempotent
    engine.dispose()
    con = sqlite3.connect(path)
    assert [r[1] for r in con.execute("PRAGMA table_info(inspections)")][-1] == "request_id"
    assert con.execute("SELECT id, class, confidence, request_id FROM inspections ORDER BY id").fetchall() == [
        (1, "Dusty", 92.0, None), (2, "Clean", 92.0, None)]
    con.execute("UPDATE inspections SET request_id='abc' WHERE id=1")
    try:
        con.execute("UPDATE inspections SET request_id='abc' WHERE id=2")
        raise AssertionError("unique index missing")
    except sqlite3.IntegrityError:
        pass


def test_new_database_is_untouched(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'new.db').as_posix()}")
    assert add_inspection_request_id(engine) is False
