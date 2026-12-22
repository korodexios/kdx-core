"""A SQLite database in a backup copy: one consistent moment, whoever is writing to it.

The file, its ``-wal`` and its ``-shm`` copied one after another belong to three moments, and
under a busy writer the copy is a corrupt database that nothing reports. SQLite's own online
backup reads one snapshot, the write-ahead log included, so the siblings are not copied.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import shutil
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from ...owner_only import SQLITE_SIBLINGS, private_dir, private_file

HEADER = b"SQLite format 3\x00"
SNAPSHOT_PREFIX = ".kdx-snapshot-"
BUSY_SECONDS = 30.0


def is_database(path: Path) -> bool:
    """Return True when *path* starts like a SQLite database; OSError when it is not readable."""
    with path.open("rb") as handle:
        return handle.read(len(HEADER)) == HEADER


def database_of(path: Path) -> str:
    """Return the name of the database *path* is a working file of (its log, its index), or ''."""
    for suffix in SQLITE_SIBLINGS:
        if path.name.endswith(suffix):
            base = path.with_name(path.name[: -len(suffix)])
            with contextlib.suppress(OSError):
                return base.name if base.is_file() and is_database(base) else ""
    return ""


def _siblings(source: Path) -> bool:
    return any(source.with_name(source.name + suffix).exists() for suffix in SQLITE_SIBLINGS)


def copy_database(source: Path, target: Path) -> None:
    """Write one consistent moment of the database *source* to *target*, with its mode and time.

    A file that only looks like a database is copied as it is, unless a log beside it says
    somebody is using it: then half of the data would be missing, and the copy fails.
    """
    private_file(target)
    try:
        _snapshot(source, target)
    except sqlite3.Error as exc:
        target.unlink(missing_ok=True)
        if _siblings(source):
            raise OSError(f"SQLite could not copy it: {exc}") from exc
        shutil.copyfile(source, target)
    shutil.copystat(source, target)


def _snapshot(source: Path, target: Path) -> None:
    # Reading a write-ahead database makes its -wal and -shm, and only a connection that may
    # write removes them again. With one of them there already, somebody else looks after them.
    mode = "ro" if _siblings(source) else "rw"
    reading = sqlite3.connect(
        f"{source.resolve().as_uri()}?mode={mode}",
        uri=True,
        timeout=BUSY_SECONDS,
        isolation_level=None,
    )
    try:
        # The open read transaction fixes the moment; a lock that stays raises here instead of
        # making the backup call wait for ever.
        reading.execute("BEGIN")
        reading.execute("SELECT count(*) FROM sqlite_master").fetchone()
        writing = sqlite3.connect(target)
        try:
            reading.backup(writing)
        finally:
            writing.close()
    finally:
        reading.close()


@contextlib.contextmanager
def steady(source: Path, scratch: Path | None = None) -> Iterator[Path]:
    """Yield a file to encrypt for *source*: itself, or a snapshot beside it for a database.

    The snapshot is clear text, so it stays next to the clear database it came from and never
    in the backup's destination. In a folder this account only reads it goes to *scratch*.
    """
    if not is_database(source):
        yield source
        return
    beside = source.parent
    folder = beside if scratch is None or os.access(beside, os.W_OK) else private_dir(scratch)
    snapshot = folder / f"{SNAPSHOT_PREFIX}{os.getpid()}-{secrets.token_hex(4)}"
    try:
        copy_database(source, snapshot)
        yield snapshot
    finally:
        snapshot.unlink(missing_ok=True)


__all__ = ["SNAPSHOT_PREFIX", "copy_database", "database_of", "is_database", "steady"]
