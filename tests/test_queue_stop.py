"""A queue task that is running can be asked to stop: it ends as cancelled and is not retried."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.queue import JobQueue, QueueTask

from .test_cli_v2 import base_args, write_root


@pytest.fixture()
def queue(tmp_path: Path) -> JobQueue:
    return JobQueue(tmp_path / "queue.sqlite3")


def test_a_queued_task_is_cancelled_at_once(queue: JobQueue) -> None:
    task = queue.submit("measure")
    assert queue.cancel(task.id) == "cancelled"
    assert queue.cancel(task.id) == ""
    assert queue.get(task.id).state == "cancelled"  # type: ignore[union-attr]


def test_a_handler_that_asks_stops_early_and_the_task_is_cancelled(queue: JobQueue) -> None:
    steps: list[int] = []

    def measure(task: QueueTask) -> dict[str, int]:
        for step in range(100):
            if task.cancel_requested():
                break
            steps.append(step)
            assert queue.cancel(task.id) == "stopping"
        return {"steps": len(steps)}

    queue.handle("measure", measure)
    task = queue.submit("measure")
    settled = queue.run_one()
    assert settled is not None
    assert (settled.id, settled.state, settled.result) == (task.id, "cancelled", {"steps": 1})
    assert queue.claim() is None


def test_a_request_from_another_process_reaches_the_handler(queue: JobQueue) -> None:
    other = JobQueue(queue.path)
    seen = threading.Event()

    def measure(task: QueueTask) -> None:
        assert not task.cancel_requested()
        other.cancel(task.id)
        for _ in range(100):
            if task.cancel_requested():
                seen.set()
                return
            threading.Event().wait(0.02)

    queue.handle("measure", measure)
    queue.submit("measure")
    settled = queue.run_one()
    assert seen.is_set() and settled is not None and settled.state == "cancelled"


def test_a_handler_that_never_asks_runs_to_its_end_and_is_done(queue: JobQueue) -> None:
    def measure(task: QueueTask) -> str:
        queue.cancel(task.id)
        return "whole"

    queue.handle("measure", measure)
    queue.submit("measure")
    settled = queue.run_one()
    assert settled is not None and (settled.state, settled.result) == ("done", "whole")


def test_a_failure_after_the_request_is_not_retried(queue: JobQueue) -> None:
    def measure(task: QueueTask) -> None:
        queue.cancel(task.id)
        raise RuntimeError("the meter is gone")

    queue.handle("measure", measure)
    queue.submit("measure", max_attempts=3)
    settled = queue.run_one()
    assert settled is not None and settled.state == "cancelled"
    assert "the meter is gone" in str(settled.error)


def test_a_task_shows_that_it_is_stopping(queue: JobQueue) -> None:
    task = queue.submit("measure")
    queue.claim(("measure",))
    assert queue.get(task.id).as_dict()["phase"] == "running"  # type: ignore[union-attr]
    queue.cancel(task.id)
    shown = queue.get(task.id).as_dict()  # type: ignore[union-attr]
    assert (shown["state"], shown["phase"], shown["cancel_requested"]) == (
        "running",
        "stopping",
        True,
    )


def test_a_restart_does_not_run_a_task_again_that_was_asked_to_stop(queue: JobQueue) -> None:
    task = queue.submit("measure")
    queue.claim(("measure",))
    queue.cancel(task.id)
    assert queue.recover() == 1
    assert queue.get(task.id).state == "cancelled"  # type: ignore[union-attr]


def test_a_task_queued_again_forgets_the_request(queue: JobQueue) -> None:
    task = queue.submit("measure")
    queue.claim(("measure",))
    queue.cancel(task.id)
    queue.recover()
    assert queue.retry(task.id)
    queue.handle("measure", lambda running: running.cancel_requested())
    settled = queue.run_one()
    assert settled is not None and (settled.state, settled.result) == ("done", False)


def test_a_queue_file_of_an_older_core_gets_the_column(tmp_path: Path) -> None:
    path = tmp_path / "queue.sqlite3"
    JobQueue(path).submit("measure")
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE tasks DROP COLUMN cancel_requested")
    assert JobQueue(path).tasks()[0].as_dict()["phase"] == "queued"  # read before any write
    older = JobQueue(path)
    older.claim(("measure",))
    assert older.cancel(1) == "stopping"


def test_the_command_says_that_the_task_was_asked(tmp_path: Path, capsys: Any) -> None:
    root = write_root(tmp_path)
    base = base_args(root)
    assert main([*base, "queue", "submit", "measure"]) == 0
    found = sorted(root.rglob("queue.sqlite3"))
    JobQueue(found[0]).claim(("measure",))
    capsys.readouterr()
    assert main([*base, "queue", "cancel", "1"]) == 0
    assert "asked to stop" in capsys.readouterr().out
    assert main([*base, "queue", "list"]) == 0
    assert "stopping" in capsys.readouterr().out
