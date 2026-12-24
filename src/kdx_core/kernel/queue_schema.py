"""The table of the durable queue: its columns, how an older file gets them, how a task ends."""

from __future__ import annotations

from typing import Final

REQUEUE: Final[str] = "UPDATE tasks SET state='queued', run_after=?, error=? WHERE id=?"
FAILED: Final[str] = "UPDATE tasks SET state='failed', finished_at=?, error=? WHERE id=?"
STOPPED: Final[str] = "UPDATE tasks SET state='cancelled', finished_at=?, error=? WHERE id=?"
INTERRUPTED: Final[str] = (
    "UPDATE tasks SET state=?, finished_at=?, error=? WHERE id=? AND state='running'"
)

SCHEMA: Final[str] = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT 'null',
    state TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    run_after REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL,
    result TEXT,
    error TEXT,
    user TEXT NOT NULL DEFAULT '',
    owner TEXT NOT NULL DEFAULT '',
    cancel_requested INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS tasks_state ON tasks (state, run_after);
"""

MIGRATIONS: Final[tuple[tuple[str, str], ...]] = (
    ("owner", "ALTER TABLE tasks ADD COLUMN owner TEXT NOT NULL DEFAULT ''"),
    (
        "cancel_requested",
        "ALTER TABLE tasks ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0",
    ),
)
"""Columns a queue file written by an older chassis lacks, and how to add them."""
