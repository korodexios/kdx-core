"""The 'not finished' marker of a backup copy.

A run writes ``.kdx-incomplete`` into its folder before the first file and removes it only
when every planned file was copied. A crash, a cancelled run or a file that failed leaves it,
so the folder - whose name is an ordinary stamp - never passes for a good backup: the
retention report counts it apart and 'restore from the newest copy' can skip it.

An encrypted copy also holds ``.kdx-encrypted``: without it a restore could not tell a file the
backup encrypted from an ``.age`` file the project itself keeps. A plain copy in which every file
ends in ``.age`` holds ``.kdx-plain`` for the same reason.
"""

from __future__ import annotations

import contextlib
import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

INCOMPLETE_MARKER = ".kdx-incomplete"
SEALED_MARKER = ".kdx-encrypted"
PLAIN_MARKER = ".kdx-plain"
MARKERS = (INCOMPLETE_MARKER, SEALED_MARKER, PLAIN_MARKER)


def is_incomplete(folder: Path) -> bool:
    """Return True when the copy in *folder* did not finish."""
    return (Path(folder) / INCOMPLETE_MARKER).is_file()


def mark_started(folder: Path, files: Sequence[Path], *, sealed: bool = False) -> None:
    """Write the marker before the first file is copied, and whether the copy is encrypted."""
    if sealed:
        note = "every file of this copy is encrypted (age); restore it with 'kdx backup restore'"
        (Path(folder) / SEALED_MARKER).write_text(note + "\n", encoding="utf-8")
    elif files and all(path.name.endswith(".age") for path in files):
        note = "the files of this copy are as the project keeps them; the backup encrypted nothing"
        (Path(folder) / PLAIN_MARKER).write_text(note + "\n", encoding="utf-8")
    _write(folder, {"reason": "running or interrupted", "planned": len(files), "copied": 0})


def mark_finished(folder: Path, planned: int, copied: int, cancelled: bool, errors: int) -> None:
    """Remove the marker after a full copy; otherwise say why the copy is short."""
    if not cancelled and not errors and copied == planned:
        with contextlib.suppress(FileNotFoundError):
            (Path(folder) / INCOMPLETE_MARKER).unlink()
        return
    reason = "cancelled" if cancelled else f"{errors} file(s) failed"
    _write(folder, {"reason": reason, "planned": planned, "copied": copied})


def _write(folder: Path, note: dict[str, Any]) -> None:
    note["at"] = round(time.time(), 3)
    (Path(folder) / INCOMPLETE_MARKER).write_text(json.dumps(note) + "\n", encoding="utf-8")


__all__ = [
    "INCOMPLETE_MARKER",
    "MARKERS",
    "PLAIN_MARKER",
    "SEALED_MARKER",
    "is_incomplete",
    "mark_finished",
    "mark_started",
]
