"""What 'kdx doctor' says about the file the durable queue lives in."""

from __future__ import annotations

import contextlib
import sqlite3
from typing import Any
from urllib.parse import quote

from ...kernel.diagnostics import DiagnosticCheck, diagnostic_check

FULL_CHECK_BYTES = 64 * 1024 * 1024
"""A bigger file is only opened and its table read: a full check would hold up the doctor."""


def store_checks(context: Any, module: str) -> tuple[DiagnosticCheck, ...]:
    """Return an error when the queue file cannot be read; it is only looked at, never made.

    The daemon starts without the queue then, and 'kdx doctor' said nothing about it.
    """
    if context is None:
        return ()
    path = context.paths.durable_dir / "jobs" / "queue.sqlite3"
    try:
        size = path.stat().st_size
        with contextlib.closing(
            sqlite3.connect(f"file:{quote(str(path))}?mode=ro", uri=True, timeout=2.0)
        ) as found:
            found.execute("SELECT count(*) FROM sqlite_master").fetchone()
            if size <= FULL_CHECK_BYTES:
                verdict = str(found.execute("PRAGMA quick_check(1)").fetchone()[0])
                if verdict != "ok":
                    raise sqlite3.DatabaseError(verdict)
    except FileNotFoundError:
        return ()
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc) or "busy" in str(exc):
            return ()  # the daemon is writing: a store in use is a store that works
        return (_broken(path, exc, module),)
    except (OSError, sqlite3.DatabaseError) as exc:
        return (_broken(path, exc, module),)
    return ()


def _broken(path: Any, exc: Exception, module: str) -> DiagnosticCheck:
    return diagnostic_check(
        "store",
        f"{path} cannot be read: {exc}",
        severity="error",
        hint="stop the daemon, move the file away (or restore it from a backup) and start again",
        module=module,
    )


__all__ = ["FULL_CHECK_BYTES", "store_checks"]
