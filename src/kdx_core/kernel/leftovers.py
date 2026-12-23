"""Files a killed write left behind: found at start, removed when nobody can be writing them.

Every atomic write goes through a sibling named after its process and thread. A power cut or
a full disk leaves that sibling, and among them may be a copy of ``users.json``.
"""

from __future__ import annotations

import contextlib
import re
import stat
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

from .instance_lock import pid_alive

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .chassis import Chassis

DAY_SECONDS = 86400.0
MAX_DEPTH = 2
MAX_ENTRIES = 20000
_OURS = re.compile(r".+\.tmp\.(\d+)\.\d+|prefs-.+\.(\d+)\.\d+\.tmp")


def _files(folder: Path, depth: int) -> Iterator[Path]:
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return
    for entry in entries:
        yield entry
        if depth and entry.is_dir() and not entry.is_symlink():
            yield from _files(entry, depth - 1)


def sweep(root: Path, folders: Iterable[Path]) -> list[Path]:
    """Remove what killed writes left in *root* and (two levels deep) in *folders*.

    Only a plain file named like one of ours, over a day old, whose process is gone.
    """
    removed: list[Path] = []
    seen = 0
    oldest = time.time() - DAY_SECONDS
    for folder, depth in [(root, 0), *((item, MAX_DEPTH) for item in dict.fromkeys(folders))]:
        for path in _files(folder, depth):
            seen += 1
            if seen > MAX_ENTRIES:
                return removed
            found = _OURS.fullmatch(path.name)
            if found is None:
                continue
            with contextlib.suppress(OSError):
                info = path.lstat()
                pid = int(found.group(1) or found.group(2))
                if not stat.S_ISREG(info.st_mode) or info.st_mtime > oldest or pid_alive(pid):
                    continue
                path.unlink()
                removed.append(path)
    return removed


def tidy(chassis: Chassis) -> None:
    """Sweep the project's own folders; the log names what went."""
    paths = chassis.paths
    removed = sweep(paths.root, (paths.state_dir, paths.durable_dir, paths.data_dir))
    if removed:
        names = ", ".join(path.name for path in removed[:5])
        chassis.logger.info("removed what killed writes left", files=len(removed), first=names)


__all__ = ["sweep", "tidy"]
