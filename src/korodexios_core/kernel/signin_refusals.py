"""Refused (429) sign-in attempts, counted for the audit log without flooding it or losing any.

Per route (``ui.sign_in``, ``ui.setup``, ``ui.password``) the first refusal is reported at once
and opens a window of REPORT_EVERY seconds. Refusals inside the window are counted per user
and address. When the window has ended, the next call of any kind (another refusal, the next
sign-in attempt) or the daemon's stop reports their sum as one summary that names who was
refused how often; at most NAMED pairs are named, the rest are counted as ``others``. So a
flood is one line a minute per route, every refusal is counted, and none is put under the
name of someone else.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

REPORT_EVERY = 60.0
"""Seconds a route's window stays open after a reported refusal."""
NAMED = 10
"""The most (user, address) pairs one summary names; further ones are counted as others."""


@dataclass(frozen=True)
class RefusalReport:
    """One audit line: how many attempts of *route* were refused, and whose."""

    route: str
    refused: int
    by: tuple[tuple[str, str, int], ...]
    others: int = 0

    def detail(self) -> dict[str, Any]:
        """Return the audit detail: the total, who (user, address, count), and the rest."""
        detail: dict[str, Any] = {
            "refused": self.refused,
            "by": [{"user": u, "address": a, "refused": n} for u, a, n in self.by],
        }
        if self.others:
            detail["others"] = self.others
        return detail

    def address(self) -> str:
        """Return the one address all these refusals came from, '' when there were several."""
        return self.by[0][1] if len(self.by) == 1 and not self.others else ""


@dataclass
class _Window:
    start: float
    counts: dict[tuple[str, str], int] = field(default_factory=dict)
    others: int = 0

    def add(self, user: str, address: str) -> None:
        key = (user, address)
        if key in self.counts or len(self.counts) < NAMED:
            self.counts[key] = self.counts.get(key, 0) + 1
        else:
            self.others += 1

    def report(self, route: str) -> RefusalReport | None:
        total = sum(self.counts.values()) + self.others
        by = tuple((u, a, n) for (u, a), n in self.counts.items())
        return RefusalReport(route, total, by, self.others) if total else None


class RefusalLog:
    """Thread-safe 429 counter; *reporter* receives each RefusalReport outside the lock."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._windows: dict[str, _Window] = {}
        self.reporter: Callable[[RefusalReport], None] | None = None

    def refused(self, route: str, user: str, address: str) -> None:
        """Count one refusal; report it at once when *route* has no open window."""
        now = self._clock()
        with self._lock:
            due = self._due(now)
            window = self._windows.get(route)
            if window is None:
                self._windows[route] = _Window(now)
                due.append(RefusalReport(route, 1, ((user, address, 1),)))
            else:
                window.add(user, address)
        self._send(due)

    def flush_due(self) -> None:
        """Report the windows that have ended (any later call does this)."""
        now = self._clock()
        with self._lock:
            due = self._due(now)
        self._send(due)

    def close(self) -> None:
        """Report every count still open (the daemon stops); nothing is left unwritten."""
        with self._lock:
            due = [self._windows[route].report(route) for route in list(self._windows)]
            self._windows.clear()
        self._send([report for report in due if report is not None])

    def clear(self) -> None:
        """Forget every open count without reporting it (a new chassis starts clean)."""
        with self._lock:
            self._windows.clear()

    def _due(self, now: float) -> list[RefusalReport]:
        due: list[RefusalReport] = []
        for route, window in list(self._windows.items()):
            if now - window.start >= REPORT_EVERY:
                del self._windows[route]
                report = window.report(route)
                if report is not None:
                    due.append(report)
        return due

    def _send(self, reports: list[RefusalReport]) -> None:
        reporter = self.reporter
        for report in reports:
            if reporter is not None:
                reporter(report)
