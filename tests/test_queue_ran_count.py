"""The job queue counts every settled task, also when two workers finish at once."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest

from kdx_core.modules.job_queue.module import JobQueueModule


class SlowCount(int):
    """An int whose addition yields, so an unguarded read-modify-write loses a count."""

    def __add__(self, other: int) -> SlowCount:
        time.sleep(0.05)
        return SlowCount(int(self) + int(other))


def test_two_workers_finishing_together_are_both_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settled = SimpleNamespace(id=1, kind="k", state="done", attempts=1, error="", as_dict=dict)
    queue: Any = SimpleNamespace(execute=lambda task, backoff: settled)
    quiet = SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None)
    monkeypatch.setattr(JobQueueModule, "logger", quiet, raising=False)
    bus = SimpleNamespace(publish=lambda *a, **k: None)
    monkeypatch.setattr(JobQueueModule, "bus", bus, raising=False)
    module = JobQueueModule()
    module._ran = SlowCount(0)
    workers = [threading.Thread(target=module._execute, args=(queue, settled)) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert module._ran == 2
