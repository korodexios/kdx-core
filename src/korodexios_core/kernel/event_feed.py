"""The live event feed of the control plane: `GET /api/v1/events`, server-sent events.

`kdx events` follows the daemon's bus from a terminal, so the feed is the chassis' own and does
not depend on a module (the web console keeps its route under `/api/v1/ui/events` for the
browser). Every connected reader gets a bounded queue: one that reads too slowly loses events
instead of slowing the module that published them.
"""

from __future__ import annotations

import contextlib
import queue
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any

from .event_access import EventGate
from .ipc import IpcRequest, IpcRoute, IpcStream

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..events.bus import Event, EventBus

EVENTS_PATH = "/api/v1/events"
SUBSCRIBER_NAME = "core.events.feed"
QUEUE_SIZE = 500
KEEPALIVE_SECONDS = 15.0
POLL_SECONDS = 0.5
"""How often an idle feed looks at *closing*, so a stopping daemon ends it within a moment."""


def frames(
    bus: EventBus,
    closing: Callable[[], bool],
    keepalive: float = KEEPALIVE_SECONDS,
    poll: float = POLL_SECONDS,
    gate: EventGate | None = None,
) -> Iterator[bytes]:
    """Yield SSE frames for every bus event until *closing*; only what *gate* lets through."""
    feed: queue.Queue[Event] = queue.Queue(maxsize=QUEUE_SIZE)
    rules = gate if gate is not None else EventGate(None, None, EVENTS_PATH)

    def deliver(event: Event) -> None:
        with contextlib.suppress(queue.Full):
            feed.put_nowait(event)

    subscription = bus.subscribe("*", deliver, name=SUBSCRIBER_NAME)
    idle = 0.0
    try:
        yield b"retry: 3000\n: connected\n\n"
        while not closing():
            try:
                event = feed.get(timeout=poll)
            except queue.Empty:
                idle += poll
                if idle >= keepalive:
                    idle = 0.0
                    yield b": keepalive\n\n"
                continue
            sent = rules.sse(event)
            if sent is None:
                return
            if sent:
                idle = 0.0
                yield sent
    finally:
        subscription.unsubscribe(bus)


def event_route(chassis: Any) -> IpcRoute:
    """Return the core route that streams the bus to a terminal or a script (role viewer)."""

    def serve(request: IpcRequest) -> IpcStream:
        gate = EventGate(chassis, request.caller, EVENTS_PATH)
        return IpcStream(frames(chassis.bus, lambda: chassis.ipc is None, gate=gate))

    return IpcRoute(
        path=EVENTS_PATH,
        handler=serve,
        module="core",
        summary="live bus events as server-sent events (what 'kdx events' follows)",
        content_type="text/event-stream",
    )
