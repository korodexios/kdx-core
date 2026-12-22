"""Periodic task scheduler: declared intervals, the chassis clock, clean stop."""

from __future__ import annotations

import threading
import time
from typing import Any, cast

import pytest

from kdx_core.events.bus import EventBus
from kdx_core.kernel.scheduler import (
    MAX_ERROR_LENGTH,
    MAX_NAME_SUFFIX,
    TASK_FAILED_EVENT,
    TASK_RUN_EVENT,
    ScheduledTask,
    TaskScheduler,
    truncate_error,
)


class FakeClock:
    """A monotonic clock the test advances by hand."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += seconds
        return self.now


def make_scheduler(**kwargs: Any) -> tuple[TaskScheduler, FakeClock]:
    """Return a scheduler on a hand-driven clock."""
    clock = FakeClock()
    return TaskScheduler(clock=clock, **kwargs), clock


def test_schedule_names_the_callback_and_defers_the_first_run() -> None:
    scheduler, clock = make_scheduler()

    def flush() -> None:
        return None

    task = scheduler.schedule(2.0, flush)
    assert task.name == "flush"
    assert task.interval_seconds == 2.0
    assert task.next_due == clock.now + 2.0
    assert task.runs == 0
    assert scheduler.schedule(1.0, flush).name == "flush-2"
    assert scheduler.schedule(1.0, flush, name="flush").name == "flush-3"


def test_schedule_rejects_a_dead_interval_or_callback() -> None:
    scheduler, _clock = make_scheduler()
    for interval in (0, -1.0, 0.0):
        with pytest.raises(ValueError):
            scheduler.schedule(interval, lambda: None)
    with pytest.raises(TypeError):
        scheduler.schedule(1.0, "not callable")  # type: ignore[arg-type]


def test_run_due_fires_once_per_interval_and_measures_duration() -> None:
    hits: list[float] = []
    scheduler, clock = make_scheduler()
    task = scheduler.schedule(1.0, lambda: hits.append(clock.now))
    clock.advance(0.5)
    assert scheduler.run_due() == []
    assert hits == []
    clock.advance(0.5)
    assert scheduler.run_due() == [task.name]
    clock.advance(0.5)
    assert scheduler.run_due() == []
    clock.advance(1.0)
    assert scheduler.run_due() == [task.name]
    assert hits == [1.0, 2.5]
    assert task.runs == 2
    assert task.next_due == 3.5
    assert task.last_duration_ms >= 0.0
    assert task.last_error == ""


def test_first_delay_and_run_now_change_only_the_first_fire() -> None:
    scheduler, _clock = make_scheduler()
    later = scheduler.schedule(1.0, lambda: None, name="later", first_delay=30.0)
    immediate = scheduler.schedule(1.0, lambda: None, name="now", run_now=True)
    assert later.next_due == 30.0
    assert immediate.next_due == 0.0
    assert scheduler.run_due() == ["now"]
    assert scheduler.next_due_in() == 1.0
    assert later.next_due == 30.0


def test_repeat_false_runs_once_and_parks_the_task() -> None:
    calls: list[int] = []
    scheduler, clock = make_scheduler()
    task = scheduler.schedule(1.0, lambda: calls.append(1), name="once", repeat=False)
    clock.advance(1.0)
    assert scheduler.run_due() == ["once"]
    assert scheduler.run_due() == []
    clock.advance(5.0)
    assert scheduler.run_due() == []
    assert task.done is True
    assert task.enabled is False
    assert calls == [1]


def test_a_failing_task_is_counted_and_never_breaks_the_loop() -> None:
    events: list[str] = []
    bus = EventBus()
    bus.subscribe(TASK_RUN_EVENT, lambda event: events.append("run"))
    bus.subscribe(TASK_FAILED_EVENT, lambda event: events.append("failed"))

    def boom() -> None:
        raise RuntimeError("nope")

    good_calls: list[int] = []
    scheduler, clock = make_scheduler(bus=bus)
    good = scheduler.schedule(1.0, lambda: good_calls.append(1), name="good")
    bad = scheduler.schedule(1.0, boom, name="bad")
    clock.advance(1.0)
    ran = scheduler.run_due()
    assert ran == ["good"]
    assert bad.failures == 1
    assert bad.last_error == "RuntimeError: nope"
    assert bad.runs == 0
    assert good.runs == 1
    clock.advance(1.0)
    scheduler.run_due()
    assert bad.failures == 2
    assert events.count("failed") == 2
    assert scheduler.failing_tasks() == (bad,)
    assert scheduler.total_runs() == 2
    assert scheduler.total_failures() == 2


def test_a_task_cannot_end_the_scheduler_with_a_base_exception() -> None:
    class TaskGone(BaseException):
        """A failure that is not an Exception subclass."""

    def quit() -> None:
        raise SystemExit(3)

    def vanish() -> None:
        raise TaskGone("gone")

    scheduler, clock = make_scheduler()
    exit_task = scheduler.schedule(1.0, quit, name="exit")
    base_task = scheduler.schedule(1.0, vanish, name="base")
    clock.advance(1.0)
    # Neither run counts as a success, and the sweep does not raise...
    assert scheduler.run_due() == []
    assert exit_task.failures == 1 and exit_task.last_error.startswith("SystemExit")
    assert base_task.failures == 1 and base_task.last_error.startswith("TaskGone")
    # ...and the scheduler keeps running for the next tasks.
    good = scheduler.schedule(1.0, lambda: None, name="good")
    clock.advance(1.0)
    assert scheduler.run_due() == [good.name]


def test_a_base_exception_leaves_the_scheduler_thread_alive() -> None:
    def quit() -> None:
        raise SystemExit(3)

    scheduler = TaskScheduler(poll_interval=0.02)
    task = scheduler.schedule(0.03, quit, name="exit")
    scheduler.start(threaded=True)
    try:
        deadline = time.monotonic() + 2.0
        while task.failures == 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert task.failures >= 1, "the task ran and its SystemExit was counted"
        time.sleep(0.1)
        assert scheduler.thread_alive is True, "a task must not end the scheduler thread"
        assert scheduler.running is True
    finally:
        scheduler.stop(timeout=1.0)


def test_ctrl_c_during_a_task_is_not_swallowed_by_the_bookkeeping() -> None:
    def interrupt() -> None:
        raise KeyboardInterrupt

    scheduler, clock = make_scheduler()
    task = scheduler.schedule(1.0, interrupt, name="ctrlc")
    clock.advance(1.0)
    # The operator interrupt belongs to the process: it passes the sweep,
    # uncounted as a task failure, exactly as it did before tasks existed.
    with pytest.raises(KeyboardInterrupt):
        scheduler.run_due()
    assert task.failures == 0
    assert task.runs == 0


def test_unschedule_withdraws_a_task_and_reports_whether_it_existed() -> None:
    scheduler, _clock = make_scheduler()
    scheduler.schedule(1.0, lambda: None, name="alpha")
    assert scheduler.unschedule("alpha") is True
    assert scheduler.unschedule("alpha") is False
    assert scheduler.tasks() == ()
    assert "alpha" not in scheduler


def test_run_task_is_the_manual_trigger_a_route_or_cli_uses() -> None:
    calls: list[int] = []
    scheduler, _clock = make_scheduler()
    scheduler.schedule(100.0, lambda: calls.append(1), name="sweep")
    assert scheduler.run_task("sweep") is True
    assert scheduler.run_task("sweep") is True
    assert calls == [1, 1]
    assert scheduler.run_task("missing") is False


def test_a_running_task_is_not_started_twice_by_a_manual_trigger() -> None:
    entered, release = threading.Event(), threading.Event()
    inside: list[int] = []

    def slow() -> None:
        inside.append(1)
        entered.set()
        release.wait(5)

    scheduler, _clock = make_scheduler()
    scheduler.schedule(100.0, slow, name="slow")
    worker = threading.Thread(target=scheduler.run_task, args=("slow",))
    worker.start()
    assert entered.wait(5)
    assert scheduler.run_task("slow") is False  # the clock's run is still going
    release.set()
    worker.join(5)
    assert inside == [1]
    assert scheduler.run_task("slow") is True  # free again once it finished
    failing, _ = make_scheduler()
    failing.schedule(100.0, lambda: 1 / 0, name="boom")
    assert failing.run_task("boom") is False and failing.task("boom").failures == 1
    assert failing.run_task("boom") is False and failing.task("boom").failures == 2


def test_a_disabled_scheduler_runs_nothing() -> None:
    scheduler, clock = make_scheduler(enabled=False)
    scheduler.schedule(1.0, lambda: None, name="quiet")
    clock.advance(10.0)
    assert scheduler.run_due() == []
    assert scheduler.run_task("quiet") is False


def test_stats_and_describe_report_the_declared_work() -> None:
    scheduler, clock = make_scheduler()
    assert scheduler.describe() == "no scheduled tasks"
    assert scheduler.stats()["scheduled"] == 0
    scheduler.schedule(1.5, lambda: None, name="sweep", module="probe")
    clock.advance(1.5)
    scheduler.run_due()
    stats = scheduler.stats()
    assert stats["scheduled"] == 1
    assert stats["runs"] == 1
    assert stats["failures"] == 0
    assert stats["enabled"] is True
    assert stats["tasks"][0]["name"] == "sweep"
    assert stats["tasks"][0]["module"] == "probe"
    assert scheduler.describe() == "1 scheduled task(s): sweep every 1.5s (1 run(s))"


def test_threaded_mode_runs_on_its_own_thread_and_stops_cleanly() -> None:
    calls: list[int] = []
    stop_together = threading.Event()
    scheduler = TaskScheduler(poll_interval=0.02)
    scheduler.schedule(0.03, lambda: calls.append(1))
    scheduler.start(threaded=True)
    assert scheduler.running is True
    assert scheduler.thread_alive is True
    deadline = time.monotonic() + 1.0
    while not calls and time.monotonic() < deadline:
        stop_together.wait(0.02)
    scheduler.stop(timeout=1.0)
    assert calls, "the scheduler thread ran the task"
    assert scheduler.running is False
    assert scheduler.thread_alive is False


def test_stop_is_idempotent_and_survives_a_scheduler_that_never_started() -> None:
    scheduler, _clock = make_scheduler()
    scheduler.stop()
    scheduler.start()
    scheduler.stop()
    scheduler.stop()
    assert scheduler.running is False


def test_task_validation_rejects_a_broken_declaration() -> None:
    with pytest.raises(ValueError):
        ScheduledTask(name="", interval_seconds=1.0, callback=lambda: None)
    with pytest.raises(ValueError):
        ScheduledTask(name="x", interval_seconds=0.0, callback=lambda: None)
    with pytest.raises(ValueError):
        ScheduledTask(name="x", interval_seconds=1.0, callback=42)  # type: ignore[arg-type]


def blow_up() -> None:
    """A callback whose failure text is longer than the scheduler keeps."""
    raise RuntimeError("detail " + "x" * 900)


def test_a_task_error_is_kept_bounded_and_marked() -> None:
    scheduler = TaskScheduler()
    scheduler.schedule(1.0, blow_up, name="index")
    assert scheduler.run_task("index") is False
    task = scheduler.task("index")
    assert task is not None
    assert len(task.last_error) == MAX_ERROR_LENGTH
    assert task.last_error.endswith("\u2026")
    assert task.last_error.startswith("RuntimeError: detail")
    assert truncate_error("short") == "short"
    assert len(truncate_error("y" * (MAX_ERROR_LENGTH + 40))) == MAX_ERROR_LENGTH


def test_unschedule_purges_the_tables_and_never_recycles_a_number() -> None:
    scheduler = TaskScheduler()
    first = scheduler.schedule(1.0, blow_up, name="sweep")
    second = scheduler.schedule(1.0, blow_up, name="sweep")
    third = scheduler.schedule(1.0, blow_up, name="sweep")
    assert [first.name, second.name, third.name] == ["sweep", "sweep-2", "sweep-3"]
    for name in ("sweep", "sweep-2", "sweep-3"):
        assert scheduler.unschedule(name) is True
        assert scheduler.unschedule(name) is False
    assert len(scheduler) == 0
    assert scheduler.tasks() == ()
    assert scheduler._order == []
    assert scheduler._bases == {}
    assert scheduler._suffixes == {}
    revived = scheduler.schedule(1.0, blow_up, name="sweep")
    assert revived.name == "sweep"
    assert scheduler.unschedule("sweep") is True
    kept = scheduler.schedule(1.0, blow_up, name="sweep")
    assert scheduler.unschedule(kept.name) is True
    assert MAX_NAME_SUFFIX >= 100
    assert scheduler.stats()["scheduled"] == 0


def test_a_task_may_unschedule_itself_during_a_sweep() -> None:
    """Self-cancellation from inside the callback is a decision, not a missed beat."""
    scheduler = TaskScheduler()
    seen: list[str] = []

    def quit_it() -> None:
        seen.append("quit")
        assert scheduler.unschedule("quit") is True
        assert scheduler.task("quit") is None

    scheduler.schedule(0.01, quit_it, name="quit")
    scheduler.schedule(0.01, lambda: seen.append("work"), name="work")
    moment = time.monotonic() + 10.0
    assert scheduler.run_due(now=moment) == ["quit", "work"]
    assert seen == ["quit", "work"]
    assert [task.name for task in scheduler.tasks()] == ["work"]
    # The next sweep is later on the same synthetic clock, past the interval.
    assert scheduler.run_due(now=time.monotonic() + 20.0) == ["work"]


def test_a_callback_may_withdraw_another_task_mid_sweep() -> None:
    """A task the sweep has already queued can be taken out before it runs."""
    scheduler = TaskScheduler()
    seen: list[str] = []

    def withdraw() -> None:
        seen.append("first")
        assert scheduler.unschedule("later") is True

    scheduler.schedule(0.01, withdraw, name="first")
    scheduler.schedule(0.01, lambda: seen.append("later"), name="later")
    assert scheduler.run_due(now=time.monotonic() + 10.0) == ["first"]
    assert seen == ["first"], "the withdrawn task is not run, and the sweep did not raise"
    assert [task.name for task in scheduler.tasks()] == ["first"]


def test_a_callback_may_schedule_work_the_current_sweep_misses() -> None:
    """Scheduling from a callback is safe, and the new task waits for the next beat."""
    scheduler = TaskScheduler()
    seen: list[str] = []

    def spawn() -> None:
        seen.append("parent")
        scheduler.schedule(0.01, lambda: seen.append("child"), name="child")

    scheduler.schedule(0.01, spawn, name="parent")
    assert scheduler.run_due(now=time.monotonic() + 10.0) == ["parent"]
    assert seen == ["parent"], "the task scheduled mid-sweep waits for the next beat"
    assert scheduler.run_due(now=time.monotonic() + 20.0) == ["parent", "child"]
    assert seen == ["parent", "parent", "child"]


class RecordingLogger:
    """A logger double that keeps every record the scheduler made, message and kwargs."""

    def __init__(self) -> None:
        self.records: list[tuple[str, str, dict[str, Any]]] = []

    def _record(self, level: str, message: str, **kwargs: Any) -> None:
        self.records.append((level, str(message), kwargs))

    def debug(self, message: str, **kwargs: Any) -> None:
        self._record("debug", message, **kwargs)

    def info(self, message: str, **kwargs: Any) -> None:
        self._record("info", message, **kwargs)

    def warning(self, message: str, **kwargs: Any) -> None:
        self._record("warning", message, **kwargs)

    def error(self, message: str, **kwargs: Any) -> None:
        self._record("error", message, **kwargs)

    def at(self, level: str) -> list[tuple[str, dict[str, Any]]]:
        """Return the (message, kwargs) pairs recorded at *level*, in order."""
        return [
            (message, kwargs) for recorded, message, kwargs in self.records if recorded == level
        ]


class StubThread:
    """A thread the scheduler believes is still alive after its join timed out."""

    def __init__(self, name: str = "kdx-scheduler") -> None:
        self.name = name
        self.joins: list[float | None] = []

    def is_alive(self) -> bool:
        return True

    def join(self, timeout: float | None = None) -> None:
        self.joins.append(timeout)


def test_the_scheduler_names_the_callback_that_is_running() -> None:
    """The scheduler knows which callback is on a worker, and forgets it when it returns."""
    scheduler = TaskScheduler()
    seen: list[str] = []

    def index() -> None:
        assert scheduler.active_task == "index", "the running task names itself"
        assert scheduler.stats()["active_task"] == "index"
        assert scheduler.active_seconds() >= 0.0
        seen.append("index")

    scheduler.schedule(0.01, index, name="index")
    assert scheduler.active_task is None
    assert scheduler.run_task("index") is True
    assert seen == ["index"]
    assert scheduler.active_task is None
    assert scheduler.active_seconds() == 0.0
    assert scheduler.stats()["active_task"] is None


def test_a_failing_callback_clears_the_active_marker() -> None:
    """A callback that raises leaves no phantom task behind to blame at shutdown."""
    scheduler = TaskScheduler()

    def boom() -> None:
        assert scheduler.active_task == "boom"
        raise RuntimeError("nope")

    scheduler.schedule(1.0, boom, name="boom")
    assert scheduler.run_task("boom") is False
    assert scheduler.active_task is None
    assert scheduler.stats()["active_task"] is None


def test_a_stop_leaves_the_queued_tasks_alone() -> None:
    """Shutdown commences: the sweep stops launching callbacks with the queue still full.

    A stop is answered by finishing what is running, never by starting something new -
    the shutdown budget cannot wait for work it has already decided to close on.
    """
    scheduler = TaskScheduler()
    seen: list[str] = []

    def first() -> None:
        seen.append("first")
        scheduler.stop()  # shutdown commences from inside the running callback

    scheduler.schedule(0.01, first, name="first")
    scheduler.schedule(0.01, lambda: seen.append("second"), name="second")
    scheduler.start()
    assert scheduler.run_due(now=time.monotonic() + 10.0) == ["first"]
    assert seen == ["first"], "a queued task never starts once stop is set"
    second = scheduler.task("second")
    assert second is not None and second.runs == 0, "queued work is skipped, not lost"


def test_a_stuck_task_is_named_when_the_stop_budget_expires() -> None:
    """A stop that times out says which task it is waiting for and for how long."""
    logger = RecordingLogger()
    scheduler = TaskScheduler(logger=logger)
    scheduler.start()
    scheduler._thread = cast(threading.Thread, StubThread())
    scheduler._active_task = "index"
    scheduler._active_since = time.monotonic() - 3.0
    scheduler.stop(timeout=0.01)
    warnings = logger.at("warning")
    named = [(message, kwargs) for message, kwargs in warnings if "index" in message]
    assert named, f"the stuck task is named in the log: {warnings}"
    message, kwargs = named[0]
    assert "outlived" in message
    assert kwargs["task"] == "index"
    assert kwargs["running_seconds"] >= 3.0
    assert kwargs["timeout"] == 0.01
    assert scheduler.running is False


def test_a_thread_alive_with_no_task_running_is_reported_too() -> None:
    """The idle variant stays honest: a live thread with no callback says so."""
    logger = RecordingLogger()
    scheduler = TaskScheduler(logger=logger)
    scheduler.start()
    scheduler._thread = cast(threading.Thread, StubThread())
    scheduler.stop(timeout=0.01)
    warnings = logger.at("warning")
    assert warnings, "a thread that outlived its join is reported, idle or not"
    assert any("no task running" in message for message, _ in warnings), warnings
    assert scheduler.active_task is None


def test_threaded_mode_names_the_task_it_cannot_stop_in_time() -> None:
    """A real callback holding the scheduler thread past its budget is the one named."""
    release = threading.Event()
    logger = RecordingLogger()
    scheduler = TaskScheduler(logger=logger, poll_interval=0.02)
    scheduler.schedule(0.02, lambda: release.wait(0.5), name="hold")
    scheduler.start(threaded=True)
    thread = scheduler._thread
    assert thread is not None
    deadline = time.monotonic() + 1.0
    while scheduler.active_task != "hold" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert scheduler.active_task == "hold", "the scheduler knows which callback is running"
    scheduler.stop(timeout=0.02)
    assert scheduler.thread_alive is False, "stop hands the thread over to the caller"
    assert scheduler.running is False
    named = [kwargs for message, kwargs in logger.at("warning") if "hold" in message]
    assert named, f"the task still running when the budget expired is named: {logger.records}"
    assert named[0]["task"] == "hold"
    assert named[0]["running_seconds"] >= 0.0
    release.set()
    thread.join(1.0)
    assert not thread.is_alive(), "the callback returned and the scheduler thread ended"
    assert scheduler.active_task is None


def test_a_keyboard_interrupt_from_a_task_leaves_the_scheduler_thread_alive() -> None:
    def interrupt() -> None:
        raise KeyboardInterrupt

    scheduler = TaskScheduler(poll_interval=0.02)
    task = scheduler.schedule(0.03, interrupt, name="interrupt")
    scheduler.start(threaded=True)
    try:
        deadline = time.monotonic() + 2.0
        while task.failures == 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert task.failures >= 1, "on its own thread it is the task failing, not the operator"
        assert scheduler.thread_alive is True
    finally:
        scheduler.stop(timeout=1.0)
