"""Keeping wall-clock slots right when the wall clock and the monotonic clock part ways.

A due moment is kept on the monotonic clock, which stands still while the machine sleeps and
does not see a corrected date. A slot such as '03:00' would then run hours off. Before every
look at the due tasks the scheduler compares the two clocks; when they moved apart, the
calendar tasks move with the wall clock. A slot that was jumped over - the machine slept, or the
date was wrong - runs at once. After a step back the task takes the next slot of the right date:
moved along with the clock alone, it would stay silent for as long as the date was wrong.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from .calendar import CalendarSpec

JUMP_SECONDS: Final[float] = 1.0
"""A smaller difference is the clock being adjusted, and adds up until it matters."""

STEP_BACK_SECONDS: Final[float] = 3600.0
"""A smaller step back repeats no slot that has just run."""


def moved_slot(calendar: CalendarSpec, due: float, moved: float, now: float, wall: float) -> float:
    """Return the due moment (monotonic) of a slot after the wall clock *moved* to *wall*."""
    shifted = due - moved
    if moved > -STEP_BACK_SECONDS:
        return shifted
    return min(shifted, now + max(0.0, calendar.next_after(wall) - wall))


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
