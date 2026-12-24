"""One task of the durable queue as it is stored: the record and its JSON columns."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Final

MAX_TEXT: Final[int] = 4000
"""Longest result or error text kept per task; the log carries the rest."""


class PermanentJobError(Exception):
    """Raised by a handler when retrying cannot help: the task fails at once."""


@dataclass(frozen=True, slots=True)
class QueueTask:
    """One task as stored."""

    id: int
    kind: str
    payload: Any
    state: str
    attempts: int
    max_attempts: int
    run_after: float
    created_at: float
    started_at: float | None
    finished_at: float | None
    result: Any
    error: str | None
    user: str
    owner: str = ""
    """'host:pid' of the process that claimed the task last; empty until claimed."""
    stopping: bool = False
    """Somebody asked this task to stop while it ran, as of when it was read."""
    ask: Callable[[], bool] | None = field(default=None, repr=False, compare=False)

    def cancel_requested(self) -> bool:
        """Return True once somebody asked this task to stop; for its handler, between steps.

        It reads the queue file, so ask between two pieces of work, not in a tight loop. A
        handler that returns after a True ends the task as ``cancelled``, with its result.
        """
        return self.stopping if self.ask is None else self.ask()

    @property
    def phase(self) -> str:
        """The state as a person reads it: ``stopping`` for a running task asked to stop."""
        return "stopping" if self.stopping and self.state == "running" else self.state

    def as_dict(self) -> dict[str, Any]:
        """Return the task as JSON."""
        return {
            "id": self.id,
            "kind": self.kind,
            "payload": self.payload,
            "state": self.state,
            "phase": self.phase,
            "cancel_requested": self.stopping,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "run_after": round(self.run_after, 3),
            "created_at": round(self.created_at, 3),
            "started_at": None if self.started_at is None else round(self.started_at, 3),
            "finished_at": None if self.finished_at is None else round(self.finished_at, 3),
            "result": self.result,
            "error": self.error,
            "user": self.user or None,
            "owner": self.owner or None,
        }


def loads(text: str | None) -> Any:
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return text


def task_of(row: sqlite3.Row) -> QueueTask:
    return QueueTask(
        id=int(row["id"]),
        kind=str(row["kind"]),
        payload=loads(row["payload"]),
        state=str(row["state"]),
        attempts=int(row["attempts"]),
        max_attempts=int(row["max_attempts"]),
        run_after=float(row["run_after"]),
        created_at=float(row["created_at"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        result=loads(row["result"]),
        error=row["error"],
        user=str(row["user"] or ""),
        owner=str(row["owner"] or ""),
        stopping="cancel_requested" in row.keys() and bool(row["cancel_requested"]),  # noqa: SIM118
    )


def payload_text(value: Any) -> str:
    """Return *value* as the JSON a handler reads back; ValueError when that is impossible.

    NaN and Infinity are Python's own spelling: a browser could not read a list with one.
    """
    return json.dumps(value, default=str, allow_nan=False)


def error_text(error: object) -> str:
    """Return *error* as text the database takes: a file name need not be UTF-8."""
    return str(error).encode("utf-8", "backslashreplace").decode("utf-8")[:MAX_TEXT]


def result_text(value: Any) -> str:
    """Return a handler's result as JSON, whatever it returned: the work is done by now."""
    try:
        text = json.dumps(value, default=str, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError):  # mixed keys, NaN, a cycle
        try:
            text = json.dumps({"text": repr(value)})
        except Exception:  # its own __repr__ raises
            text = json.dumps({"text": f"<{type(value).__name__}>"})
    return text if len(text) <= MAX_TEXT else json.dumps({"truncated": text[:MAX_TEXT]})
