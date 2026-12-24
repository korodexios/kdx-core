"""When the automatic copy is due after a start, and what the doctor says about its clock."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Final

from ...kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity
from .marker import is_incomplete
from .retention import standing_copies

GRACE: Final[float] = 60.0
"""Seconds a daemon settles before an overdue copy starts, so booting never opens with one."""


def first_delay(dest: Path, interval: float) -> float:
    """Return the wait before the first copy: what is left since the newest finished one.

    A daemon restarted more often than *interval* would otherwise never copy at all.
    """
    try:
        ended = [at for at, folder in standing_copies(dest) if not is_incomplete(folder)]
    except OSError:  # an unreadable destination is for the doctor to name
        ended = []
    left = interval - max(0.0, time.time() - ended[-1]) if ended else 0.0
    return min(interval, max(GRACE, left))


def clock_check(module: Any, name: str, what: str, key: str) -> DiagnosticCheck:
    """Say why *what* has no task here: its clock is off, or runs in the daemon's process."""
    context = module.context
    scheduler = context.scheduler if context is not None else None
    if scheduler is None or not scheduler.enabled:
        return DiagnosticCheck(
            name=name,
            message=f"{what} has no clock to run on",
            severity=DiagnosticSeverity.WARNING,
            hint=f"set core.scheduler.enabled to true, or leave {key} at 0",
            module=module.name,
        )
    if not scheduler.running:
        # a command initializes the modules it looks at and never starts them
        return DiagnosticCheck(
            name=name, message=f"{what} runs in the daemon, not in this command", module=module.name
        )
    return DiagnosticCheck(
        name=name,
        message=f"{what} declared no task on a running clock",
        severity=DiagnosticSeverity.WARNING,
        hint="restart the module to declare it again",
        module=module.name,
    )


__all__ = ["GRACE", "clock_check", "first_delay"]
