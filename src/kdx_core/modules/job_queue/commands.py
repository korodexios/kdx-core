"""The commands of 'kdx queue'."""

from __future__ import annotations

import json

from ...cli.render import dump_json, ntr, print_table, tr, write_line
from ...constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...kernel.cli_contract import CliRequest
from ...kernel.queue import JobQueue, QueueTask


def _queue(request: CliRequest) -> JobQueue:
    return request.context.job_queue()


def _print(task: QueueTask) -> None:
    write_line(json.dumps(task.as_dict(), indent=2, sort_keys=True, default=str))


def list_tasks(request: CliRequest) -> int:
    queue = _queue(request)
    tasks = queue.tasks(state=request.option("state"), limit=int(request.option("limit") or 50))
    if request.flag("as_json"):
        dump_json({"stats": queue.stats(), "tasks": [task.as_dict() for task in tasks]})
        return int(ExitCode.SUCCESS)
    if not tasks:
        write_line(f"{TAG_NOTE} " + tr("the queue is empty"))
        return int(ExitCode.SUCCESS)
    print_table(
        [
            [str(t.id), t.kind, t.phase, f"{t.attempts}/{t.max_attempts}", t.error or "-"]
            for t in tasks
        ],
        headers=("id", "kind", "state", "attempts", "error"),
    )
    return int(ExitCode.SUCCESS)


def show_task(request: CliRequest) -> int:
    task = _queue(request).get(int(request.option("task_id")))
    if task is None:
        write_line(f"{TAG_ERROR} " + tr("no such task"))
        return int(ExitCode.ERROR)
    if request.flag("as_json"):
        dump_json(task.as_dict())
    else:
        _print(task)
    return int(ExitCode.SUCCESS)


def submit_task(request: CliRequest) -> int:
    try:
        payload = json.loads(str(request.option("payload") or "null"))
    except ValueError as exc:
        write_line(f"{TAG_ERROR} " + tr("--payload is not valid JSON: {error}", error=str(exc)))
        return int(ExitCode.USAGE_ERROR)
    try:
        task = _queue(request).submit(
            str(request.option("kind")),
            payload,
            max_attempts=int(request.option("max_attempts") or 3),
            delay=float(request.option("delay") or 0.0),
        )
    except ValueError as exc:
        write_line(f"{TAG_ERROR} " + tr("the task was not accepted: {error}", error=str(exc)))
        return int(ExitCode.USAGE_ERROR)
    if request.flag("as_json"):
        dump_json(task.as_dict())
    else:
        write_line(f"{TAG_OK} " + tr("queued task {id} ({kind})", id=task.id, kind=task.kind))
    return int(ExitCode.SUCCESS)


def _report(request: CliRequest, done: bool, message: str) -> int:
    """Print the outcome of cancel or retry; *message* is already translated."""
    if request.flag("as_json"):
        dump_json({"id": int(request.option("task_id")), "changed": done})
    else:
        write_line(f"{TAG_OK if done else TAG_NOTE} {message}")
    return int(ExitCode.SUCCESS if done else ExitCode.ERROR)


def cancel_task(request: CliRequest) -> int:
    task_id = int(request.option("task_id"))
    done = _queue(request).cancel(task_id)
    if done == "stopping":
        told = tr("task {id} is running; it was asked to stop", id=task_id)
        return _report(request, True, told)
    if done:
        return _report(request, True, tr("task {id} cancelled", id=task_id))
    return _report(request, False, tr("task {id} is neither queued nor running", id=task_id))


def retry_task(request: CliRequest) -> int:
    task_id = int(request.option("task_id"))
    if _queue(request).retry(task_id):
        return _report(request, True, tr("task {id} queued again", id=task_id))
    return _report(request, False, tr("task {id} is not failed or cancelled", id=task_id))


def purge_tasks(request: CliRequest) -> int:
    removed = _queue(request).purge(older_than_days=float(request.option("days") or 0.0))
    if request.flag("as_json"):
        dump_json({"removed": removed})
    else:
        write_line(
            f"{TAG_OK} "
            + ntr("{count} finished task removed", "{count} finished tasks removed", removed)
        )
    return int(ExitCode.SUCCESS)


__all__ = [
    "cancel_task",
    "list_tasks",
    "purge_tasks",
    "retry_task",
    "show_task",
    "submit_task",
]
