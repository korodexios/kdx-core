"""Follow a live feed in the terminal and stop at the first Ctrl+C or SIGTERM.

The chassis owns the signal handlers, so a signal arrives as a recorded shutdown request, not
as an exception. A read that blocks on a quiet socket would notice it only at the next item
(the daemon sends a keepalive every 15 s), and a person pressing Ctrl+C once would see nothing
happen. The feed is read on a helper thread; the caller waits on a queue in short steps and
looks at the request between them.
"""

from __future__ import annotations

import queue
import signal
import threading
from collections.abc import Iterable, Iterator
from typing import Protocol, TypeVar

from ..constants import ExitCode

T = TypeVar("T")
STEP_SECONDS = 0.2


class StopSignals(Protocol):
    """What the follow loops read from the chassis signal coordinator."""

    @property
    def shutdown_requested(self) -> bool: ...

    @property
    def signal_number(self) -> int | None: ...


class _Failed:
    def __init__(self, error: BaseException) -> None:
        self.error = error


_END = object()


def stop_code(signals: StopSignals | None) -> int | None:
    """Return the exit code of a recorded stop signal (130, 143), or None when none came."""
    if signals is None or not signals.shutdown_requested:
        return None
    return int(ExitCode.from_signal(signals.signal_number or int(signal.SIGINT)))


def until_stopped(
    feed: Iterable[T], signals: StopSignals, *, step: float = STEP_SECONDS
) -> Iterator[T]:
    """Yield the items of *feed* until it ends or a stop signal is recorded.

    An error of the feed is raised here, in the caller's thread. When a signal ends the loop,
    the helper thread is left blocked on its read; it is a daemon thread and goes with the
    process.
    """
    items: queue.Queue[object] = queue.Queue(maxsize=256)

    def pump() -> None:
        try:
            for item in feed:
                items.put(item)
        except BaseException as error:  # handed to the caller, raised there
            items.put(_Failed(error))
        items.put(_END)

    threading.Thread(target=pump, name="kdx-follow", daemon=True).start()
    while not signals.shutdown_requested:
        try:
            item = items.get(timeout=step)
        except queue.Empty:
            continue
        if item is _END:
            return
        if isinstance(item, _Failed):
            raise item.error
        yield item  # type: ignore[misc]
