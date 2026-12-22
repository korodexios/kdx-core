"""What one open event feed may carry, asked again for every event.

A feed outlives the request that opened it. Between two events the person may be removed, given
another role, or the console closed to theirs, so each event is checked against the user store
and the configuration as they are now (live_caller.py, console_access.py). The feeds of the
chassis, the console and the WebSocket share this one gate.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from .audit import shown_to
from .console_access import application_event, console_role, current_door, reads_console
from .live_caller import LiveCaller, Revoked
from .token_paths import opens

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..events.bus import Event
    from .users import Caller


class EventGate:
    """The rules of one feed: who listens, through which port, on which path."""

    def __init__(self, chassis: Any, caller: Caller | None, path: str) -> None:
        self._chassis = chassis
        self._live = LiveCaller(caller, getattr(chassis, "users", None))
        self._path = path
        self._door = current_door()

    @property
    def caller(self) -> Caller | None:
        """Return the listener as of the last check."""
        return self._live.caller

    def check(self) -> Caller | None:
        """Return the listener as the store has them now; raise Revoked when they may not stay."""
        caller = self._live.check()
        if caller is not None and not opens(caller.paths, self._path):
            raise Revoked
        return caller

    def admits(self, event: Event) -> bool:
        """Return whether the listener may hear *event*; raise Revoked to end the feed."""
        caller = self.check()
        if self._chassis is None:
            return True
        if reads_console(caller, console_role(self._chassis.config), self._door):
            return True
        return application_event(self._chassis.registry, event)

    def frame(self, event: Event) -> dict[str, Any] | None:
        """Return *event* as this listener may see it, or None when it is not theirs."""
        if not self.admits(event):
            return None
        return {
            "name": event.name,
            "source": event.source,
            "at": round(event.at, 3),
            "sequence": event.sequence,
            "payload": shown_to(self.caller, event.payload),
        }

    def sse(self, event: Event) -> bytes | None:
        """Return *event* as a server-sent frame, b'' when not theirs, None to end the feed."""
        try:
            frame = self.frame(event)
        except Revoked:  # the user was removed, or their token changed
            return None
        return f"data: {json.dumps(frame, default=str)}\n\n".encode() if frame else b""
