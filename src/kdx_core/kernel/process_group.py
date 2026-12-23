"""Ending a child process and everything it started, on every platform, in bounded time.

``context.run_process`` puts each child in a group of its own (a new session on POSIX, a new
process group on Windows), so a timeout or a cancel can reach the grandchildren too:

1. polite: SIGTERM to the group (POSIX), CTRL_BREAK_EVENT to the group (Windows);
2. after ``grace`` seconds, for good: SIGKILL to the group, ``taskkill /T /F`` on Windows;
3. last resort: ``Popen.kill()`` on the child itself.

:func:`end_rest` does the same for what a child that has already ended left behind.
:func:`reap` then waits a bounded time, so a child that survives everything (a zombie held by
a stuck kernel call, a failed taskkill) can never hang the caller; it reports exit code ``-1``.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time
from typing import Any, Final

from ..system_tools import windows_tool
from .proc_start import process_created_at
from .windows_children import descendants, process_table

TERM_GRACE: Final[float] = 3.0
"""Seconds between the polite request and the forced end."""
REAP_WAIT: Final[float] = 10.0
"""Seconds :func:`reap` waits for the exit status before giving up."""
TASKKILL_TIMEOUT: Final[float] = 10.0


def group_flags() -> dict[str, Any]:
    """Return Popen keyword arguments that put the child in a group of its own."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    return {"start_new_session": True}


def end_group(process: subprocess.Popen[Any], grace: float = TERM_GRACE) -> None:
    """End *process* and everything it started: polite first, then for good."""
    _polite(process)
    deadline = time.monotonic() + grace
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=grace)
        # The leader is gone; what it started has the rest of the grace, then ends too.
        while _group_alive(process.pid) and time.monotonic() < deadline:
            time.sleep(0.02)
        if not _group_alive(process.pid):
            return
    _forced(process)
    with contextlib.suppress(OSError):
        process.kill()  # the child itself, should the group call have missed it


def end_rest(process: subprocess.Popen[Any], grace: float = TERM_GRACE) -> None:
    """End what an already finished *process* left running; nothing left costs no wait."""
    if os.name != "nt":
        end_group(process, grace)
        return
    born = process_created_at(process.pid)  # its handle is still ours, so the id still means it
    if born is not None:
        left = descendants(process_table(), process.pid, born, process_created_at)
        if left:
            _taskkill(left)


def reap(process: subprocess.Popen[Any], timeout: float = REAP_WAIT, unknown: int = -1) -> int:
    """Return the exit code, waiting at most *timeout* seconds; *unknown* when it never came."""
    try:
        return int(process.wait(timeout=timeout))
    except subprocess.TimeoutExpired:
        return unknown


def finish(process: subprocess.Popen[Any], *, whole_group: bool = False) -> int:
    """Return the exit code: a running child is ended with its group; *whole_group*: always."""
    if process.poll() is None:
        end_group(process)
    elif whole_group:
        end_rest(process)
    return reap(process)


def _polite(process: subprocess.Popen[Any]) -> None:
    if os.name == "nt":
        # A child in its own process group receives CTRL_BREAK like a Ctrl+Break at a console.
        with contextlib.suppress(OSError, ValueError):
            process.send_signal(getattr(signal, "CTRL_BREAK_EVENT", signal.SIGTERM))
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        _killpg(process.pid, signal.SIGTERM)


def _group_alive(pgid: int) -> bool:
    """Return True while a process of the group is left (POSIX; False on Windows)."""
    if os.name == "nt":
        return False
    try:
        _killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # macOS says so about a group of zombies too: the deadline ends the wait
    return True


def _forced(process: subprocess.Popen[Any]) -> None:
    if os.name == "nt":
        _taskkill([process.pid])
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        _killpg(process.pid, getattr(signal, "SIGKILL", signal.SIGTERM))


def _taskkill(pids: list[int]) -> None:
    """End *pids*; /T walks each child tree, which Windows has no process group call for."""
    named = [part for pid in pids for part in ("/PID", str(pid))]
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            [windows_tool("taskkill"), *named, "/T", "/F"],
            capture_output=True,
            check=False,
            timeout=TASKKILL_TIMEOUT,
        )


def _killpg(pgid: int, sig: int) -> None:
    """Signal a process group (POSIX only; getattr keeps the Windows type check quiet)."""
    getattr(os, "killpg")(pgid, sig)  # noqa: B009 - os.killpg does not exist on Windows


__all__ = [
    "REAP_WAIT",
    "TASKKILL_TIMEOUT",
    "TERM_GRACE",
    "end_group",
    "end_rest",
    "finish",
    "group_flags",
    "reap",
]
