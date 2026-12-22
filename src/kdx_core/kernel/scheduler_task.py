"""One periodic task: what was declared, and everything known about its runs."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from .calendar import CalendarSpec

MAX_ERROR_LENGTH: Final[int] = 500
"""Longest task error the scheduler keeps: the traceback belongs in the log."""
_NAME_PATTERN = re.compile(r"[^a-z0-9_.-]+")


def truncate_error(text: str, limit: int = MAX_ERROR_LENGTH) -> str:
    """Return *text* capped at *limit* characters, marked as truncated.

    A task that fails every tick would otherwise carry one ever-longer string in
    every status snapshot and every 'kdx doctor' run; the detail is in the log.
    """
    clean = str(text)
    if len(clean) <= limit:
        return clean
    return clean[: max(1, limit - 1)].rstrip() + "\u2026"


def task_name(value: Any, fallback: str = "task") -> str:
    """Return a safe, readable task name for *value*.

    A task name is a label, not a file name: it shows up in events, in 'kdx
    doctor', and in repr() output, so it is normalised rather than rejected.
    """
    text = str(value or "").strip()
    if not text:
        return fallback
    cleaned = _NAME_PATTERN.sub("_", text).strip("_")
    return cleaned or fallback


@dataclass(slots=True)
class ScheduledTask:
    """One declared periodic task and everything known about its runs."""

    name: str
    interval_seconds: float
    callback: Callable[[], Any]
    repeat: bool = True
    first_delay: float | None = None
    module: str = ""
    next_due: float = 0.0
    runs: int = 0
    failures: int = 0
    last_run: float | None = None
    last_duration_ms: float = 0.0
    last_error: str = ""
    enabled: bool = True
    done: bool = False
    jitter: float = 0.0
    """Fraction of the interval each wait is randomly stretched or shortened by."""
    calendar: CalendarSpec | None = None
    """Set by schedule_at: the next run is a wall-clock slot, not an interval away."""
    constraint: CalendarSpec | None = None
    """Set by schedule(window=..., days=...): a due moment outside it moves into it."""

    def __post_init__(self) -> None:
        self.last_error = truncate_error(str(self.last_error))
        if not str(self.name).strip():
            raise ValueError("a scheduled task needs a name")
        if not callable(self.callback):
            raise ValueError(f"task {self.name!r} needs a callable callback")
        if float(self.interval_seconds) <= 0:
            raise ValueError(
                f"task {self.name!r} needs a positive interval_seconds, got {self.interval_seconds}"
            )

    def record_error(self, text: str) -> str:
        """Store *text*, capped, as this task's last error and return what was kept."""
        self.last_error = truncate_error(text)
        return self.last_error

    @property
    def overdue(self) -> bool:
        """Return True when the task is due right now (not done, not disabled)."""
        return bool(self.enabled) and not self.done

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly view shown by 'kdx doctor' and status."""
        return {
            "name": self.name,
            "interval_seconds": round(float(self.interval_seconds), 6),
            "repeat": bool(self.repeat),
            "runs": int(self.runs),
            "failures": int(self.failures),
            "last_run": round(self.last_run, 3) if self.last_run is not None else None,
            "last_duration_ms": round(float(self.last_duration_ms), 3),
            "last_error": self.last_error,
            "enabled": bool(self.enabled),
            "done": bool(self.done),
            "module": self.module,
            "jitter": round(float(self.jitter), 6),
            "calendar": self.calendar.describe() if self.calendar else None,
            "constraint": self.constraint.describe() if self.constraint else None,
        }
