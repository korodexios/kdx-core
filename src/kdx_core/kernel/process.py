"""Supervised child processes: a time limit, output in the log, and a clean end at stop.

Modules often wrap a tool written in another language - ``ffmpeg``, ``yt-dlp``, a Node
renderer. Calling ``subprocess.run`` directly leaves four gaps the chassis exists to
close: no time limit, output lost or written to stdout, a child that outlives the daemon,
and a grandchild that outlives the child. ``ProcessSupervisor.run`` closes all four: the
child runs in its own process group, every output line goes to the logger, a timeout or a
chassis stop kills the whole group, and the outcome is published as
``core.process.finished``.
"""

from __future__ import annotations

import collections
import contextlib
import json
import os
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Final, Unpack

from ..config.url_secrets import mask_url_credentials
from ..exceptions import KdxError
from .audit import redact_detail
from .process_group import Job, finish, gather, group_flags
from .process_options import JsonOptions, RunOptions, RunPlan, child_environment

__all__ = [
    "PROCESS_FINISHED_EVENT",
    "ProcessError",
    "ProcessResult",
    "ProcessSupervisor",
]

PROCESS_FINISHED_EVENT: Final[str] = "core.process.finished"
POLL: Final[float] = 0.05
MAX_LINE_CHARS: Final[int] = 64 * 1024
"""The longest output line kept in a result's tail or written to the log; the rest is counted."""


class ProcessError(KdxError):
    """A supervised process could not start, or failed while ``check=True`` was set."""

    def __init__(
        self, message: str, *, result: ProcessResult | None = None, hint: str | None = None
    ) -> None:
        super().__init__(message, hint=hint)
        self.result = result


@dataclass(slots=True)
class ProcessResult:
    """How one supervised process ended."""

    name: str
    command: tuple[str, ...]
    returncode: int
    seconds: float
    timed_out: bool = False
    cancelled: bool = False
    stdout: str = ""
    stderr: str = ""
    """The last TAIL_LINES lines of each stream; the full output is in the log."""

    @property
    def ok(self) -> bool:
        """Return True for a clean exit (code 0, not timed out, not cancelled)."""
        return self.returncode == 0 and not self.timed_out and not self.cancelled

    def as_dict(self) -> dict[str, Any]:
        """Return the result as JSON (the event payload)."""
        return {
            "name": self.name,
            "command": safe_argv(self.command),
            "returncode": self.returncode,
            "seconds": round(self.seconds, 3),
            "timed_out": self.timed_out,
            "cancelled": self.cancelled,
            "ok": self.ok,
        }


@dataclass(slots=True)
class _Running:
    name: str
    command: tuple[str, ...]
    process: subprocess.Popen[str]
    started: float = field(default_factory=time.monotonic)
    cancel: threading.Event = field(default_factory=threading.Event)
    job: Job | None = None


class _Streams:
    """The trailing output lines a result keeps."""

    def __init__(self, limit: int | None) -> None:
        self.stdout: collections.deque[str] = collections.deque(maxlen=limit)
        self.stderr: collections.deque[str] = collections.deque(maxlen=limit)

    def texts(self) -> dict[str, Any]:
        """Return both tails as the result's fields."""
        return {"stdout": "\n".join(self.stdout), "stderr": "\n".join(self.stderr)}


def _wait(running: _Running, timeout: float | None) -> bool:
    """Wait for the child, its cancel flag or the time limit; True when it timed out."""
    deadline = float("inf") if timeout is None else running.started + float(timeout)
    while running.process.poll() is None and not running.cancel.is_set():
        if time.monotonic() >= deadline:
            return True
        time.sleep(POLL)
    return False


def _failure(result: ProcessResult) -> ProcessError:
    """Return the error ``check=True`` raises for *result*."""
    if result.timed_out:
        reason = "timed out"
    elif result.cancelled:
        reason = "was cancelled"
    else:
        reason = f"exited {result.returncode}"
    last_line = result.stderr.splitlines()[-1] if result.stderr else None
    return ProcessError(f"process {result.name!r} {reason}", result=result, hint=last_line)


class ProcessSupervisor:
    """Runs child processes for modules and ends all of them when the chassis stops."""

    def __init__(self, *, logger: Any = None, bus: Any = None) -> None:
        self._logger = logger
        self._bus = bus
        self._running: dict[int, _Running] = {}
        self._guard = threading.Lock()
        self._closed = threading.Event()

    def run(
        self, command: Sequence[str | os.PathLike[str]], **options: Unpack[RunOptions]
    ) -> ProcessResult:
        """Run *command* (an argument list, never a shell string) and wait for it.

        The options are those of ``ProcessOptions`` plus *tail_lines*: how many trailing
        lines of each stream the result keeps (``None`` keeps everything, for output that
        must be parsed whole).
        """
        if isinstance(command, str | bytes) or not command:
            raise TypeError("run_process needs a non-empty argument list, not a shell string")
        plan = RunPlan(**options)
        argv = tuple(os.fspath(part) for part in command)
        running = self._launch(argv, plan)
        streams = _Streams(plan.tail_lines)
        said = f"process {running.name!r} started"
        self._log(plan.level, said, pid=running.process.pid, command=safe_argv(argv))
        threads = self._attach(running, plan, streams)
        timed_out = _wait(running, plan.timeout)
        cancelled = running.cancel.is_set() and running.process.poll() is None
        returncode = finish(running.process, whole_group=plan.end_whole_group, job=running.job)
        for thread in threads:
            thread.join(timeout=2.0)
        with self._guard:
            self._running.pop(id(running), None)
        result = ProcessResult(
            name=running.name,
            command=argv,
            returncode=returncode,
            seconds=time.monotonic() - running.started,
            timed_out=timed_out,
            cancelled=cancelled,
            **streams.texts(),
        )
        self._finish(result, plan.level)
        if plan.check and not result.ok:
            raise _failure(result)
        return result

    def _launch(self, argv: tuple[str, ...], plan: RunPlan) -> _Running:
        """Start the child in its own process group and remember it."""
        label = plan.name or Path(argv[0]).stem or "process"
        if self._closed.is_set():
            raise ProcessError(f"cannot start {label!r}: the chassis is stopping")
        env = child_environment(plan.env, inherit_secrets=plan.env_inherit_secrets)
        try:
            process = subprocess.Popen(
                argv,
                cwd=None if plan.cwd is None else os.fspath(plan.cwd),
                env=env,
                stdin=subprocess.PIPE if plan.stdin is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                **group_flags(suspended=plan.end_whole_group),
            )
        except (OSError, ValueError) as exc:
            raise ProcessError(
                f"cannot start {label!r}: {exc}",
                hint=f"check that {argv[0]!r} is installed and on PATH, and that cwd exists",
            ) from exc
        running = _Running(label, argv, process, job=gather(process, plan.end_whole_group))
        with self._guard:
            self._running[id(running)] = running
        return running

    def _attach(
        self, running: _Running, plan: RunPlan, streams: _Streams
    ) -> list[threading.Thread]:
        """Start the threads that read the child's output and feed its input.

        A child that never reads its input fills the pipe and blocks the writer. On the
        calling thread that would hold the timeout, the cancel flag and the chassis stop
        hostage, so the input is fed from a thread of its own.
        """
        process = running.process
        jobs: list[tuple[str, Callable[[], None]]] = [
            (
                "stdout",
                partial(
                    self._pump,
                    running.name,
                    "stdout",
                    process.stdout,
                    tail=streams.stdout,
                    level=plan.level,
                ),
            ),
            (
                "stderr",
                partial(
                    self._pump,
                    running.name,
                    "stderr",
                    process.stderr,
                    tail=streams.stderr,
                    level=plan.level,
                ),
            ),
        ]
        if plan.stdin is not None and process.stdin is not None:
            jobs.append(("stdin", partial(_feed_stdin, process.stdin, plan.stdin)))
        threads = [
            threading.Thread(target=job, name=f"kdx-proc-{running.name}-{stream}", daemon=True)
            for stream, job in jobs
        ]
        for thread in threads:
            thread.start()
        return threads

    def _log(self, level: str, message: str, **fields: Any) -> None:
        if self._logger is not None:
            getattr(self._logger, level)(message, **fields)

    def run_json(
        self, command: Sequence[str | os.PathLike[str]], **options: Unpack[JsonOptions]
    ) -> dict[str, Any]:
        """Run *command*, parse its standard output as one JSON object, and return it.

        Anything else raises ProcessError with the argument list, the exit code (or
        timeout), and the last stderr line in the message, and the full result attached
        as ``error.result`` - so a project never invents its own timeout and error text.
        """
        timeout = options.setdefault("timeout", 60.0)
        result = self.run(command, **options, tail_lines=None)
        argv = " ".join(result.command)
        last = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else None
        if not result.ok:
            reason = (
                f"timed out after {timeout}s"
                if result.timed_out
                else "was cancelled"
                if result.cancelled
                else f"exited {result.returncode}"
            )
            raise ProcessError(
                f"process {result.name!r} {reason}: {argv}"
                + (f" (stderr: {last})" if last else ""),
                result=result,
                hint=last,
            )
        try:
            payload = json.loads(result.stdout)
        except ValueError as exc:
            raise ProcessError(
                f"process {result.name!r} printed no valid JSON: {argv} ({exc})",
                result=result,
                hint="the command must print one JSON object on stdout",
            ) from exc
        if not isinstance(payload, dict):
            raise ProcessError(
                f"process {result.name!r} printed JSON that is not an object: {argv}",
                result=result,
            )
        return payload

    def active(self) -> list[dict[str, Any]]:
        """Return the processes running right now."""
        with self._guard:
            return [
                {
                    "name": item.name,
                    "pid": item.process.pid,
                    "seconds": round(time.monotonic() - item.started, 3),
                    "command": safe_argv(item.command),
                }
                for item in self._running.values()
            ]

    def terminate_all(self, timeout: float = 5.0) -> int:
        """Stop every running child and refuse new ones; return how many were running.

        Waits up to *timeout* for the callers of run() to collect their results.
        """
        self._closed.set()
        with self._guard:
            victims = list(self._running.values())
        for item in victims:
            item.cancel.set()
        deadline = time.monotonic() + max(0.0, float(timeout))
        while time.monotonic() < deadline:
            with self._guard:
                if not self._running:
                    break
            time.sleep(POLL)
        if victims and self._logger is not None:
            self._logger.info("child processes stopped", count=len(victims))
        return len(victims)

    def reopen(self) -> None:
        """Accept new processes again (a chassis that restarts in the same process)."""
        self._closed.clear()

    def _pump(
        self, label: str, stream: str, pipe: Any, *, tail: collections.deque[str], level: str
    ) -> None:
        """Forward one output stream to the log, line by line, keeping the tail.

        A line is read at most MAX_LINE_CHARS at a time, so a child that never prints a newline
        cannot grow one string until the daemon runs out of memory. A tail that keeps everything
        (``tail_lines=None``, output parsed whole) still gets whole lines; the log never does.
        """
        if pipe is None:
            return
        limit = MAX_LINE_CHARS if tail.maxlen is not None else None
        try:
            for line in bounded_lines(pipe, limit):
                tail.append(line)
                if line.strip():
                    self._log(level, cut_line(line), process=label, stream=stream)
        except (OSError, ValueError):
            return

    def _finish(self, result: ProcessResult, level: str) -> None:
        self._log(
            level if result.ok else "warning",
            f"process {result.name!r} finished",
            returncode=result.returncode,
            seconds=round(result.seconds, 3),
            timed_out=result.timed_out,
            cancelled=result.cancelled,
        )
        if self._bus is not None:
            self._bus.publish(PROCESS_FINISHED_EVENT, result.as_dict(), source="process")


def cut_line(line: str, limit: int = MAX_LINE_CHARS) -> str:
    """Return *line* cut to *limit* characters, saying how many were left out."""
    if len(line) <= limit:
        return line
    return f"{line[:limit]} ... [{len(line) - limit} more characters cut]"


def bounded_lines(pipe: Any, limit: int | None) -> Iterator[str]:
    """Yield the lines of a text *pipe* without their ending, each cut to *limit* characters.

    The rest of a cut line is read and dropped in *limit*-sized pieces and only counted.
    """
    while True:
        piece = pipe.readline(limit) if limit else pipe.readline()
        if not piece:
            return
        if not limit or piece.endswith("\n") or len(piece) < limit:
            yield piece.rstrip("\r\n")
            continue
        dropped = 0
        while True:
            more = pipe.readline(limit)
            dropped += len(more.rstrip("\r\n"))
            if not more or more.endswith("\n"):
                break
        yield f"{piece} ... [{dropped} more characters cut]"


def safe_argv(argv: Sequence[str]) -> list[str]:
    """Return *argv* fit for a log line or an event: secret flags and URL passwords masked.

    The log and the event feed are read by every viewer, so '--token VALUE',
    '--password=VALUE' and 'https://user:pass@host' never reach them in clear. The child
    itself still receives the real arguments.
    """
    masked = redact_detail([str(part) for part in argv])
    return [str(mask_url_credentials(item)) for item in masked]


def _feed_stdin(pipe: Any, text: str) -> None:
    """Write *text* to the child's input and close it; a child that exits early ends it."""
    with contextlib.suppress(OSError, ValueError):
        pipe.write(text)
    with contextlib.suppress(OSError, ValueError):
        pipe.close()
