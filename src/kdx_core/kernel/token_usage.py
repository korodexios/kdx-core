"""When and from where each user's token was last used, written in batches.

The control plane notes every request a named user makes (a token or a console session made
from it) in memory only; a timer writes the newest use per user to ``data/users.seen.json``
(owner-only) at most once a minute, and once more when the process ends. A request never
waits for the disk. 'kdx users list' shows it, and the level's idle limit for tokens
(``core.security.level``) reads it.
"""

from __future__ import annotations

import atexit
import contextlib
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import jsonio
from ..fsio import atomic_write_text

USAGE_FILE_NAME = "users.seen.json"
FLUSH_SECONDS = 60.0


@dataclass(frozen=True, slots=True)
class Usage:
    """The newest use of one user's tokens: when, from which address, and by which token."""

    at: float = 0.0
    address: str = ""
    old_at: float = 0.0
    """The newest use of the token a rotation replaced, while it still works."""

    def as_dict(self) -> dict[str, Any]:
        return {"at": round(self.at, 3), "from": self.address, "old_at": round(self.old_at, 3)}


def _parse(item: Any) -> Usage | None:
    try:
        return Usage(
            float(item.get("at", 0)), str(item.get("from", "")), float(item.get("old_at", 0))
        )
    except (AttributeError, TypeError, ValueError):
        return None


def _newer(one: Usage | None, other: Usage | None) -> Usage:
    """Return the newest of both, field by field (two processes may each have noted one)."""
    a, b = one or Usage(), other or Usage()
    latest = a if a.at >= b.at else b
    return Usage(latest.at, latest.address, max(a.old_at, b.old_at))


class UsageLog:
    """The in-memory notes of one users file, and their batched write."""

    def __init__(
        self,
        path: Path,
        *,
        clock: Callable[[], float] = time.time,
        flush_seconds: float = FLUSH_SECONDS,
    ) -> None:
        self.path = Path(path)
        self._clock = clock
        self._flush_seconds = flush_seconds
        self._lock = threading.Lock()
        self._pending: dict[str, Usage] = {}
        self._timer: threading.Timer | None = None
        self._registered = False
        self._cache: tuple[tuple[int, int, int] | None, dict[str, Usage]] = (None, {})

    def note(self, name: str, address: str = "", *, old: bool = False) -> None:
        """Remember that *name* was just used from *address*; cheap, never touches the disk."""
        now = self._clock()
        with self._lock:
            known = self._pending.get(name) or Usage()
            self._pending[name] = (
                Usage(known.at, known.address, now)
                if old
                else Usage(now, str(address or ""), known.old_at)
            )
            if self._timer is None:
                self._timer = threading.Timer(self._flush_seconds, self.flush)
                self._timer.daemon = True
                self._timer.start()
            if not self._registered:
                atexit.register(self.flush)
                self._registered = True

    def _read_file(self) -> dict[str, Usage]:
        try:
            raw = jsonio.load_path(self.path)
        except (OSError, ValueError):
            return {}
        users = raw.get("users") if isinstance(raw, dict) else None
        if not isinstance(users, dict):  # only notes: a damaged file is no notes, not a fault
            return {}
        found = {str(name): _parse(item) for name, item in users.items()}
        return {name: usage for name, usage in found.items() if usage is not None}

    def _read(self) -> dict[str, Usage]:
        """Return the file's notes, read again only when the file changed (not per request)."""
        try:
            status = self.path.stat()
            stamp: tuple[int, int, int] | None = (status.st_ino, status.st_mtime_ns, status.st_size)
        except OSError:
            stamp = None
        if stamp is None or stamp != self._cache[0]:
            self._cache = (stamp, self._read_file() if stamp is not None else {})
        return dict(self._cache[1])

    def flush(self) -> None:
        """Merge the notes into the file (newest wins) and forget them."""
        with self._lock:
            pending, self._pending = self._pending, {}
            timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()
        if not pending:
            return
        merged = self._read()
        for name, usage in pending.items():
            merged[name] = _newer(merged.get(name), usage)
        payload = {"schema": 1, "users": {name: u.as_dict() for name, u in sorted(merged.items())}}
        with contextlib.suppress(OSError):
            atomic_write_text(
                self.path, json.dumps(payload, indent=2) + "\n", private=True, fsync=False
            )

    def last(self, name: str) -> float:
        """Return when *name* was last used (either token), or 0.0 when never."""
        usage = self.usage().get(name)
        return max(usage.at, usage.old_at) if usage is not None else 0.0

    def usage(self) -> dict[str, Usage]:
        """Return the newest known use of every user: the file plus what is not written yet."""
        merged = self._read()
        with self._lock:
            pending = dict(self._pending)
        for name, usage in pending.items():
            merged[name] = _newer(merged.get(name), usage)
        return merged
