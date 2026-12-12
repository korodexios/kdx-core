"""Slow down password guessing per user name and per client address.

Every attempt is counted when it begins (``begin``) and taken back when it was right
(``settle``), so parallel guesses cannot slip past the wait. The first FREE_TRIES failures of
a key cost nothing; each further failure makes the key
wait min(30 * 2**k, 900) seconds, k being the failures past the free ones minus one.
Success clears the name's record, never the address's: one address cannot reset its
own count by signing in to an account it owns.

At most 4096 keys are remembered. A key whose quiet hour has passed (it would start from zero
anyway) is forgotten at the next attempt. A new key takes the place of the oldest key that is not
waiting; a waiting key is never forgotten to make room, so a flood of fresh names or addresses
cannot buy a blocked one new free tries. When every key waits, a new one waits too (429).

``refusals`` (``kernel/signin_refusals.py``) counts the refused (429) attempts for the audit
log; every attempt first reports the summaries whose minute has ended.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable

from .signin_refusals import RefusalLog

FREE_TRIES = 5
BASE_WAIT = 30
MAX_WAIT = 900
QUIET_RESET = 3600
"""Seconds without a failure after which a key starts again from zero."""
_TRACKED = 4096
_EXPONENT_CAP = 5  # 30 * 2**5 already exceeds MAX_WAIT


class SignInLimiter:
    """Thread-safe failure counter with exponential waits, at most 4096 keys (see above)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        # key -> (failures, blocked until, last failure); "n:" keys are names, "a:" addresses.
        self._table: OrderedDict[str, tuple[int, float, float]] = OrderedDict()
        self.refusals = RefusalLog(clock)

    def begin(self, name: str, address: str) -> int:
        """Start one attempt atomically: return the wait, or 0 after counting it as a failure.

        Counting before the password is checked lets no parallel burst slip past the wait;
        ``settle`` takes the count back when the attempt turns out right.
        """
        self.refusals.flush_due()
        now = self._clock()
        with self._lock:
            self._purge(now)
            until = max(
                (self._table.get(key, (0, 0.0, 0.0))[1] for key in self._keys(name, address)),
                default=0.0,
            )
            if until > now:
                return math.ceil(until - now)
            full = self._make_room(self._keys(name, address), now)
            if full:
                return full
            self._count(name, address, now, 1)
        return 0

    def _purge(self, now: float) -> None:
        """Forget the keys past their quiet hour; the table is ordered by the last change, so
        they are at its front (and none of them waits: a wait ends within MAX_WAIT)."""
        while self._table:
            key, (_, until, last) = next(iter(self._table.items()))
            if now - last <= QUIET_RESET or until > now:
                return
            del self._table[key]

    def _make_room(self, keys: tuple[str, ...], now: float) -> int:
        """Free a place for each new key in *keys*; return the wait when every key is waiting."""
        needed = len(self._table) + sum(key not in self._table for key in keys) - _TRACKED
        if needed <= 0:
            return 0
        free = [key for key, (_, until, _) in self._table.items() if until <= now][:needed]
        if len(free) < needed:
            soonest = min(until for _, until, _ in self._table.values() if until > now)
            return max(1, math.ceil(soonest - now))
        for key in free:  # the oldest first: the table keeps the order of the last change
            del self._table[key]
        return 0

    def settle(self, name: str, address: str, *, ok: bool) -> None:
        """End an attempt from ``begin``: a right password clears the name, frees the address."""
        if not ok:
            return
        with self._lock:
            self._table.pop(f"n:{name}", None)
            self._count(name, address, self._clock(), -1, only_address=True)

    def _count(
        self, name: str, address: str, now: float, step: int, *, only_address: bool = False
    ) -> None:
        for key in self._keys(name, address)[1 if only_address else 0 :]:
            # a failure moves the key to the end (newest change); a withdrawal keeps its place
            # and its time, so the table stays ordered by the last failure (``_purge``)
            take = self._table.pop if step > 0 else self._table.get
            old, until, last = take(key, (0, 0.0, 0.0))
            count = max(0, (old if now - last <= QUIET_RESET else 0) + step)
            if step > 0:
                until = 0.0
                if count > FREE_TRIES:
                    exponent = min(count - FREE_TRIES - 1, _EXPONENT_CAP)
                    until = now + min(BASE_WAIT * 2**exponent, MAX_WAIT)
            elif count <= FREE_TRIES:
                until = 0.0
            if count:
                self._table[key] = (count, until, last if step < 0 else now)
            else:
                self._table.pop(key, None)

    def clear(self) -> None:
        """Forget every failure (a new chassis starts clean)."""
        with self._lock:
            self._table.clear()
        self.refusals.clear()

    def tracked(self) -> int:
        """Return how many keys are remembered."""
        with self._lock:
            return len(self._table)

    @staticmethod
    def _keys(name: str, address: str) -> tuple[str, str]:
        return f"n:{name}", f"a:{address}"
