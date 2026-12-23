"""run_process(end_whole_group=True): nothing the child started is left when run() returns."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from kdx_core.kernel.process import ProcessSupervisor
from kdx_core.kernel.windows_children import Known, descendants

LEAVES_ONE_BEHIND = """
import pathlib, subprocess, sys, time
beat = "import pathlib, signal, sys, time\\n"
if sys.platform != "win32":
    beat += "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
beat += "while True:\\n    pathlib.Path(sys.argv[1]).write_text(str(time.time()))\\n"
beat += "    time.sleep(0.05)"
quiet = {"stdin": -3, "stdout": -3, "stderr": -3}
subprocess.Popen([sys.executable, "-c", beat, sys.argv[1]], **quiet)
while not pathlib.Path(sys.argv[1]).exists():
    time.sleep(0.02)
"""


def beats(path: Path) -> bool:
    """Return True while the process left behind still writes to *path*."""
    before = path.read_text()
    time.sleep(0.5)
    return path.read_text() != before


def leave_one(supervisor: ProcessSupervisor, path: Path, **options: bool) -> float:
    started = time.monotonic()
    argv = [sys.executable, "-c", LEAVES_ONE_BEHIND, str(path)]
    assert supervisor.run(argv, timeout=30, **options).ok  # type: ignore[arg-type]
    return time.monotonic() - started


def test_a_background_child_stays_unless_the_caller_wants_the_group_gone(tmp_path: Path) -> None:
    supervisor = ProcessSupervisor()
    leave_one(supervisor, tmp_path / "gone", end_whole_group=True)
    assert not beats(tmp_path / "gone")


@pytest.mark.posix
def test_by_default_what_a_child_left_on_purpose_lives_on(tmp_path: Path) -> None:
    import os
    import signal

    path = tmp_path / "beat"
    argv = [sys.executable, "-c", LEAVES_ONE_BEHIND + "import os; print(os.getpid())", str(path)]
    result = ProcessSupervisor().run(argv, timeout=30)
    try:
        assert beats(path)
    finally:
        os.killpg(int(result.stdout), signal.SIGKILL)


def test_a_child_that_left_nothing_behind_costs_no_wait() -> None:
    started = time.monotonic()
    result = ProcessSupervisor().run([sys.executable, "-c", "print(1)"], end_whole_group=True)
    assert result.ok
    assert result.stdout == "1"
    assert time.monotonic() - started < 2.5  # below the grace a stubborn group is given


def test_run_json_takes_it_too() -> None:
    code = "print('{}')"
    assert ProcessSupervisor().run_json([sys.executable, "-c", code], end_whole_group=True) == {}


def test_descendants_are_found_through_a_parent_that_has_ended() -> None:
    table = [Known(11, 10), Known(12, 11), Known(20, 1), Known(13, 12), Known(10, 1)]
    born = {11: 105.0, 12: 106.0, 13: 107.0}
    assert descendants(table, 10, 100.0, born.get) == [11, 12, 13]


def test_an_older_process_with_a_reused_parent_id_is_left_alone() -> None:
    table = [Known(11, 10), Known(12, 11), Known(14, 10), Known(10, 14)]
    born = {11: 50.0, 14: 101.0}
    assert descendants(table, 10, 100.0, born.get) == [14]  # 11 is older than the child itself
    assert descendants(table, 10, 100.0, lambda _pid: None) == []  # unknown age: not ours to end
