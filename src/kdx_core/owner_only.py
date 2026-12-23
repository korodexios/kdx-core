"""One rule for whatever may hold a secret: only the account that runs the project reads it.

Files that can carry a secret are 0600 (POSIX): users and the session secret, the audit log,
the discovery file with its token, the TLS key, the job queue (task payloads) and the module
databases - each SQLite file with its ``-wal``, ``-shm`` and ``-journal`` siblings - and the
log files. The runtime folders (``var/``) and the durable folder (``data/``) are 0700, so a
file a module writes there without asking is covered too.

Only bits are taken away, never given, and only on what this account owns: a folder someone
shared on purpose with a group loses that, which is the point. Windows ignores mode bits;
there files go through :func:`kdx_core.paths.restrict_to_owner` (an ACL).
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

PRIVATE_FILE = 0o600
PRIVATE_DIR = 0o700
SQLITE_SIBLINGS = ("-wal", "-shm", "-journal")


def tighten(path: str | os.PathLike[str], mode: int) -> bool:
    """Drop every permission bit of *path* outside *mode*; return whether it is now within it."""
    target = Path(path)
    if os.name == "nt":
        if target.is_dir():
            return False  # folder ACLs: verify in Windows CI
        from .paths import restrict_to_owner

        return restrict_to_owner(target)
    try:
        status = target.stat()
        current = status.st_mode & 0o777
        if current & ~mode and status.st_uid == getattr(os, "getuid", lambda: -1)():
            os.chmod(target, current & mode)
            current &= mode
    except OSError:
        return False
    return not current & ~mode


def private_parents(folder: str | os.PathLike[str]) -> Path:
    """Create *folder* and every missing one above it owner-only; one that exists is not touched.

    Whoever writes the first file into ``var/`` or ``data/`` makes the folder, so a command that
    only reads leaves none behind.
    """
    target = Path(folder)
    missing: list[Path] = []
    at = target
    while not at.exists() and at != at.parent:
        missing.append(at)
        at = at.parent
    for item in reversed(missing):
        item.mkdir(mode=PRIVATE_DIR, exist_ok=True)
    return target


def private_dir(path: str | os.PathLike[str]) -> Path:
    """Create *path* (and its parents) if needed and make it owner-only; return it."""
    target = private_parents(path)
    tighten(target, PRIVATE_DIR)
    return target


def private_file(path: str | os.PathLike[str]) -> Path:
    """Create *path* empty if missing, owner-only from its first byte, and tighten it; return it."""
    target = Path(path)
    with contextlib.suppress(FileExistsError):
        os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_FILE))
    tighten(target, PRIVATE_FILE)
    return target


def private_database(path: str | os.PathLike[str]) -> Path:
    """Make a SQLite file and its existing siblings owner-only before SQLite opens it.

    SQLite gives a new ``-wal``/``-shm``/``-journal`` file the mode of the database file, so a
    0600 database keeps its siblings 0600 too; siblings left from before are tightened here.
    """
    target = private_file(path)
    for suffix in SQLITE_SIBLINGS:
        sibling = target.with_name(target.name + suffix)
        if sibling.exists():
            tighten(sibling, PRIVATE_FILE)
    return target
