"""Following a live feed in the terminal ends at the first Ctrl+C or SIGTERM."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from typing import Any

import pytest

from kdx_core.cli.follow_stop import stop_code, until_stopped
from kdx_core.cli.jobs import follow_job

from .test_jobs_cli import daemon, wait_for  # noqa: F401 - the fixture is used by name


class Signals:
    """The two things the follow loops read from the chassis signal coordinator."""

    def __init__(self) -> None:
        self.shutdown_requested = False
        self.signal_number: int | None = None

    def arrive(self, signum: int) -> None:
        self.signal_number = signum
        self.shutdown_requested = True


def test_a_quiet_feed_ends_at_the_signal_not_at_its_next_item() -> None:
    signals = Signals()
    never = threading.Event()

    def feed() -> Any:
        yield "first"
        never.wait(30)  # a daemon that sends nothing more (its keepalive comes every 15 s)
        yield "late"

    seen: list[str] = []
    started = time.monotonic()
    for item in until_stopped(feed(), signals, step=0.05):
        seen.append(item)
        signals.arrive(int(signal.SIGTERM))
    assert seen == ["first"] and time.monotonic() - started < 2
    assert stop_code(signals) == 128 + int(signal.SIGTERM)
    never.set()


def test_a_feed_ends_normally_and_its_error_reaches_the_caller() -> None:
    signals = Signals()
    assert list(until_stopped(iter([1, 2, 3]), signals, step=0.05)) == [1, 2, 3]
    assert stop_code(signals) is None

    def broken() -> Any:
        yield 1
        raise ConnectionResetError("gone")

    with pytest.raises(ConnectionResetError):
        list(until_stopped(broken(), signals, step=0.05))


def test_following_a_job_stops_at_the_signal() -> None:
    signals = Signals()

    class Running:
        def request(self, route: str, **_: Any) -> tuple[int, Any]:
            return 200, {"state": "running", "output": "", "seconds": 1}

    def sleep(_: float) -> None:
        signals.arrive(int(signal.SIGINT))

    assert follow_job(Running(), "job-1", sleep=sleep, signals=signals) == 130  # type: ignore[arg-type]


@pytest.mark.skipif(os.name == "nt", reason="SIGTERM to a child is POSIX")
def test_kdx_events_ends_at_the_first_sigterm(daemon) -> None:  # noqa: F811
    child = subprocess.Popen(
        [sys.executable, "-m", "kdx_core", *daemon.args, "events"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        wait_for(
            lambda: any(
                sub.name == "core.events.feed" for sub in daemon.chassis.bus._subscriptions
            ),
            timeout=30,
        )
        child.send_signal(signal.SIGTERM)
        assert child.wait(timeout=5) == 128 + int(signal.SIGTERM)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
