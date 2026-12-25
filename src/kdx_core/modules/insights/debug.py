"""The debug record: single steps in order, on this machine only.

It may hold what a command was given and the trace of an error, so nothing here is ever sent: the
sums are the only thing a sender is given, and this module does not know one. The record ends by
itself, has a size limit, and secrets are masked in it the way they are in the log.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Final

from ... import jsonio
from ...fsio import atomic_write_text
from ...kernel.log_redact import redacted

LONGEST: Final[float] = 24 * 3600.0
LIMIT: Final[int] = 2 * 1024 * 1024
MAX_TEXT: Final[int] = 8000


class Steps:
    """One file of steps; the first line says when the record ends."""

    def __init__(self, path: Path, *, limit: int = LIMIT) -> None:
        self._path, self._limit = path, limit
        self._lock = threading.Lock()
        self._lines: list[str] = []
        self._until = 0.0
        try:
            first, *lines = path.read_text(encoding="utf-8").splitlines()
            self._until, self._lines = float(jsonio.loads(first)["until"]), lines
        except (OSError, ValueError, KeyError, TypeError):
            return

    def begin(self, seconds: float) -> None:
        """Start a new record of *seconds*, a day at most."""
        with self._lock:
            self._until = time.time() + min(max(0.0, seconds), LONGEST)
            self._lines = []
            self._write()

    @property
    def begun(self) -> bool:
        """Return True once a record was started, also when its time is over."""
        return self._until > 0

    def left(self) -> float:
        """Return the seconds until the record ends; 0 when it is over or was never begun."""
        return max(0.0, self._until - time.time())

    def note(self, kind: str, *, text: str, **more: Any) -> None:
        """Keep one step; the oldest ones go when the file would grow over its limit."""
        step = {
            "at": round(time.time(), 3),
            "kind": kind,
            "text": redacted(text)[:MAX_TEXT],
            **more,
        }
        with self._lock:
            if not self.left():
                return
            self._lines.append(json.dumps(step))
            size = sum(len(line.encode()) + 1 for line in self._lines) + 64
            if size > self._limit:
                while size > self._limit // 2 and self._lines:
                    size -= len(self._lines.pop(0).encode()) + 1
                self._write()
            else:
                with self._path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(self._lines[-1] + "\n")

    def read(self) -> list[dict[str, Any]]:
        """Return the steps, the oldest first."""
        with self._lock:
            return [jsonio.loads(line) for line in self._lines]

    def clear(self) -> None:
        """Forget the record, the file too."""
        with self._lock:
            self._lines, self._until = [], 0.0
            self._path.unlink(missing_ok=True)

    def _write(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        head = json.dumps({"until": self._until})
        atomic_write_text(self._path, "\n".join([head, *self._lines]) + "\n")


class StepHandler(logging.Handler):
    """Puts warnings and errors of the log, with their trace, among the steps."""

    def __init__(self, steps: Steps) -> None:
        super().__init__(logging.WARNING)
        self._steps = steps
        self.setFormatter(logging.Formatter("%(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        """Note one record; a failure here must not break what was being logged."""
        try:
            self._steps.note("log", text=self.format(record), level=record.levelname)
        except (OSError, ValueError):
            self.handleError(record)


__all__ = ["LIMIT", "LONGEST", "StepHandler", "Steps"]
