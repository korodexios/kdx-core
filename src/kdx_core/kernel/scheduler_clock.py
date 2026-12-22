"""Keeping wall-clock slots right when the wall clock and the monotonic clock part ways.

A due moment is kept on the monotonic clock, which stands still while the machine sleeps and
does not see a corrected date. A slot such as '03:00' would then run hours off. Before every
look at the due tasks the scheduler compares the two clocks; when they moved apart, the
calendar tasks move with the wall clock. A slot the machine slept through runs on waking.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

JUMP_SECONDS: Final[float] = 1.0
"""A smaller difference is the clock being adjusted, and adds up until it matters."""


class WallWatch:
    """Knows how far the wall clock is from the monotonic one, and reports a jump once."""

    def __init__(self, clock: Callable[[], float], wall: Callable[[], float]) -> None:
        self._clock, self._wall = clock, wall
        self._offset = float(wall()) - float(clock())

    def jumped(self) -> float:
        """Return the seconds the wall clock jumped since the last call, 0.0 when it did not."""
        offset = float(self._wall()) - float(self._clock())
        moved = offset - self._offset
        if abs(moved) < JUMP_SECONDS:
            return 0.0
        self._offset = offset
        return moved
