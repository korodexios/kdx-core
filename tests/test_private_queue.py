"""The job queue is owner-only, with its WAL siblings: a task payload may carry a secret.

Before, 'data/jobs/queue.sqlite3' was created with the umask (0644) while the audit log and
users.json were 0600, so every local account could read queued payloads.
"""

from __future__ import annotations

import os
import sqlite3
import stat
from pathlib import Path

import pytest

from kdx_core.kernel.queue import JobQueue

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX modes; Windows uses ACLs")


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_a_new_queue_and_its_siblings_are_owner_only(tmp_path: Path) -> None:
    old = os.umask(0o022)
    try:
        path = tmp_path / "jobs" / "queue.sqlite3"
        queue = JobQueue(path)
        queue.submit("mail", {"password": "s3cret"})
        reader = sqlite3.connect(path)  # an open connection keeps -wal and -shm on disk
        reader.execute("SELECT count(*) FROM tasks").fetchall()
        queue.submit("mail", {"password": "again"})
        files = sorted(path.parent.iterdir())
        assert any(item.name.endswith("-wal") for item in files), files
        for item in files:
            assert _mode(item) == 0o600, (item.name, oct(_mode(item)))
        reader.close()
    finally:
        os.umask(old)


def test_a_queue_left_readable_is_tightened_on_open(tmp_path: Path) -> None:
    path = tmp_path / "jobs" / "queue.sqlite3"
    JobQueue(path).submit("mail", {"to": "x"})
    for item in path.parent.iterdir():
        os.chmod(item, 0o644)
    JobQueue(path).submit("mail", {"to": "y"})
    for item in path.parent.iterdir():
        assert _mode(item) == 0o600, (item.name, oct(_mode(item)))
