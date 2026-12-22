"""A replay guard for the receiving side of a signed webhook.

``verify`` proves a delivery is genuine and fresh (inside the timestamp window), but the same
genuine request sent twice inside that window passes twice. ``ReplayGuard`` remembers the
delivery ids it accepted for as long as the window lasts and refuses a repeat:

    guard = ReplayGuard(window=300)
    if verify(secret, stamp, body, signature) and guard.check(delivery, stamp):
        handle(body)

Check the signature first: only a genuine delivery should take a place in the memory. Use the
``delivery`` field of the signed body (the ``X-Kdx-Delivery`` header carries the same id, but
the header itself is not signed). The memory is bounded (``max_entries``): when it is full the
oldest ids go first, and a timestamp older than the window is refused anyway, so an id that
fell out cannot be replayed once its window has passed. Thread-safe, stdlib only.
"""

from __future__ import annotations

import collections
import threading
import time

DEFAULT_WINDOW = 300.0
"""Seconds, the same tolerance ``verify`` uses by default."""
DEFAULT_MAX_ENTRIES = 100_000


class ReplayGuard:
    """Remembers accepted delivery ids for *window* seconds; refuses a repeat."""

    def __init__(
        self, window: float = DEFAULT_WINDOW, *, max_entries: int = DEFAULT_MAX_ENTRIES
    ) -> None:
        self.window = max(1.0, float(window))
        self.max_entries = max(1, int(max_entries))
        self._seen: collections.OrderedDict[str, float] = collections.OrderedDict()
        self._lock = threading.Lock()
        self.refused = 0

    def check(self, delivery: str, timestamp: str | float, *, now: float | None = None) -> bool:
        """Return True the first time *delivery* is seen inside the window, else False.

        An empty id, a timestamp that is not a number, or one outside the window is refused.
        """
        clock = time.time() if now is None else float(now)
        try:
            stamp = float(timestamp)
        except (TypeError, ValueError):
            stamp = float("nan")
        key = str(delivery or "").strip()
        with self._lock:
            self._forget(clock)
            fresh = abs(clock - stamp) <= self.window  # False for nan
            if not key or not fresh or key in self._seen:
                self.refused += 1
                return False
            self._seen[key] = clock + self.window
            while len(self._seen) > self.max_entries:
                self._seen.popitem(last=False)
            return True

    def __len__(self) -> int:
        with self._lock:
            return len(self._seen)

    def _forget(self, clock: float) -> None:
        """Drop ids whose window has passed (they are stored oldest first)."""
        while self._seen:
            key, until = next(iter(self._seen.items()))
            if until >= clock:
                return
            del self._seen[key]
