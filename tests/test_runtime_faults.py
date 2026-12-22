"""What one bad file, handler or client may break: itself, and nothing beside it."""

from __future__ import annotations

import asyncio
import contextlib
import json
import socket
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core import jsonio, yamlio
from kdx_core.events.bus import EventBus
from kdx_core.exceptions import ConfigFileError
from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.cli_contract import CliCommand
from kdx_core.kernel.jobs import JobRegistry
from kdx_core.kernel.locks import NamedLockRegistry
from kdx_core.kernel.queue import JobQueue
from kdx_core.kernel.reload import reload_guarded, serve_reload_request
from kdx_core.kernel.websocket import WebSocket, WebSocketClosed, limit_sends

from .test_console_role import fetch, until
from .test_console_token import build


def port_of(chassis: Chassis) -> int:
    return int(chassis.ipc.discovery.port)  # type: ignore[union-attr]


def owner(chassis: Chassis) -> str:
    return str(chassis.ipc.discovery_token)  # type: ignore[union-attr]


# -- the queue ---------------------------------------------------------------------------


@pytest.mark.parametrize("result", [{1: "a", "b": 2}, float("nan"), {"x": {1, 2}}])
def test_finished_work_is_settled_whatever_it_returned(tmp_path: Path, result: Any) -> None:
    queue = JobQueue(tmp_path / "queue.sqlite3")
    queue.handle("odd", lambda task: result)
    queue.submit("odd")
    settled = queue.run_one()
    assert settled is not None and settled.state == "done"
    json.dumps(settled.as_dict(), allow_nan=False)


def test_sys_exit_in_a_handler_ends_the_task(tmp_path: Path) -> None:
    queue = JobQueue(tmp_path / "queue.sqlite3")
    queue.handle("quits", lambda task: sys.exit(3))
    queue.submit("quits", max_attempts=1)
    settled = queue.run_one()
    assert settled is not None and settled.state == "failed" and "SystemExit" in str(settled.error)


def test_an_ending_that_could_not_be_written_is_written_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue = JobQueue(tmp_path / "queue.sqlite3")
    runs: list[int] = []
    queue.handle("work", lambda task: runs.append(task.id))
    task = queue.submit("work")
    with monkeypatch.context() as patch:

        def full(*_args: Any) -> None:
            raise sqlite3.OperationalError("database or disk is full")

        patch.setattr(queue, "complete", full)
        with pytest.raises(sqlite3.OperationalError):
            queue.run_one()
        with pytest.raises(sqlite3.OperationalError):
            queue.settle_pending()
    assert queue.get(task.id).state == "running"  # type: ignore[union-attr]
    assert [item.state for item in queue.settle_pending()] == ["done"]
    assert runs == [task.id] and queue.settle_pending() == []


def test_a_sealed_payload_that_does_not_open_ends_the_attempt(tmp_path: Path) -> None:
    class Sealer:
        def opened(self, task: Any) -> Any:
            raise RuntimeError("the master key is gone")

    queue = JobQueue(tmp_path / "queue.sqlite3")
    task = queue.submit("x", max_attempts=1)
    queue.sealer = Sealer()
    assert queue.claim(("x",)) is None
    stored = queue.get(task.id)
    assert stored is not None and stored.state == "failed" and "master key" in str(stored.error)


def test_many_attempts_do_not_overflow_the_backoff(tmp_path: Path) -> None:
    queue = JobQueue(tmp_path / "queue.sqlite3")
    task = queue.submit("x", max_attempts=5000)
    assert task.max_attempts == 1000
    queue.claim(("x",))
    with sqlite3.connect(queue.path) as db:
        db.execute("UPDATE tasks SET attempts=4000, max_attempts=5000")
    db.close()
    assert queue.fail(task.id, "again").state == "queued"


def test_the_queue_route_refuses_what_no_client_could_read(project_root: Path) -> None:
    chassis = build(project_root)
    try:
        port, token = port_of(chassis), owner(chassis)
        good = {"kind": "k", "payload": 1}
        for more in (
            {"payload": float("nan")},
            {"delay": float("inf")},
            {"delay": "abc"},
            {"max_attempts": 10**30},
        ):
            answer = fetch(port, "POST", "/api/v1/queue", token, {**good, **more})
            assert answer[0] == 400, (more, answer)
        assert fetch(port, "POST", "/api/v1/queue", token, good)[0] == 202
        assert fetch(port, "GET", f"/api/v1/queue?limit={10**30}&id={10**30}", token)[0] in (
            200,
            404,
        )
    finally:
        chassis.shutdown()


# -- sys.exit() --------------------------------------------------------------------------


def test_sys_exit_in_a_command_is_its_exit_code(project_root: Path) -> None:
    chassis = build(project_root)
    command = CliCommand(
        name="quits", help="ends", handler=lambda request: sys.exit("no such thing")
    )
    chassis.registry.get("heartbeat").commands.append(command)  # type: ignore[union-attr]
    try:
        port, token = port_of(chassis), owner(chassis)
        status, body, *_ = fetch(port, "POST", "/api/v1/rpc", token, {"command": "quits"})
        assert status == 200 and body["result"]["exit_code"] == 1 and "no such thing" in str(body)
        for _ in range(6):  # more than the slots for background jobs
            sent = {"command": "quits", "background": True}
            assert fetch(port, "POST", "/api/v1/rpc", token, sent)[0] == 202
            assert until(lambda: chassis.jobs.running() == 0)
    finally:
        chassis.shutdown()


def cancelled(*_args: Any) -> Any:
    raise asyncio.CancelledError


def test_an_asyncio_cancellation_ends_its_own_part_only(tmp_path: Path) -> None:
    queue = JobQueue(tmp_path / "q.sqlite3")
    queue.handle("odd", cancelled)
    queue.submit("odd", {}, max_attempts=1)
    ended = queue.run_one()
    assert ended is not None and ended.state == "failed" and "CancelledError" in str(ended.error)
    jobs = JobRegistry()
    job = jobs.submit("odd", lambda _job: cancelled)
    assert until(lambda: job.state == "failed")
    bus = EventBus()
    heard: list[str] = []
    bus.subscribe("x", cancelled)
    bus.subscribe("x", lambda event: heard.append(event.name))
    bus.publish("x")
    assert heard == ["x"]


def test_an_error_about_a_file_name_that_is_no_text_is_stored(tmp_path: Path) -> None:
    def fails(_task: Any) -> None:
        raise ValueError("no such file \udcff.txt")

    queue = JobQueue(tmp_path / "q.sqlite3")
    queue.handle("odd", fails)
    queue.submit("odd", {}, max_attempts=1)
    ended = queue.run_one()
    assert ended is not None and ended.state == "failed" and "udcff.txt" in str(ended.error)


def test_sys_exit_in_a_job_frees_its_slot() -> None:
    registry = JobRegistry()
    job = registry.submit("x", lambda job: lambda: sys.exit(1))
    assert until(lambda: job.state == "failed")


def test_sys_exit_in_a_subscriber_does_not_reach_the_publisher() -> None:
    bus, seen = EventBus(), []
    bus.subscribe("a", lambda event: sys.exit(7))
    bus.subscribe("a", seen.append)
    assert bus.publish("a") == 1 and len(seen) == 1


# -- reload ------------------------------------------------------------------------------


def test_a_reload_survives_a_deeply_nested_file(project_root: Path) -> None:
    main = project_root / "kdx.yml"
    main.write_text("app: {}\n", encoding="utf-8")
    chassis = build(project_root)
    try:
        before = chassis.config
        main.write_text("a: " + "[" * 50_000, encoding="utf-8")
        assert reload_guarded(chassis)["reloaded"] is False
        assert chassis.config is before
        main.write_text("app: {}\n", encoding="utf-8")
        (project_root / "kdx.local.vault").write_text("[" * 100_000, encoding="utf-8")
        reload_guarded(chassis)
        assert fetch(port_of(chassis), "GET", "/health")[0] == 200
    finally:
        chassis.shutdown()


def test_a_request_that_arrives_during_a_reload_is_not_forgotten(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chassis = build(project_root)
    try:
        monkeypatch.setattr(Chassis, "reload_config", lambda self: self.signals.request_reload())
        chassis.signals.request_reload()
        serve_reload_request(chassis)
        assert chassis.signals.reload_requested
    finally:
        chassis.shutdown()


def test_yaml_and_json_report_deep_nesting_as_bad_input(tmp_path: Path) -> None:
    import yaml

    with pytest.raises(yaml.YAMLError):
        yamlio.safe_load("[" * 50_000)
    from kdx_core.config.loaders import load_config_file

    path = tmp_path / "kdx.yml"
    path.write_text("a: " + "[" * 50_000, encoding="utf-8")
    with pytest.raises(ConfigFileError, match="nested too deeply"):
        load_config_file(path)
    assert json.loads(jsonio.dumps({"a": [float("inf"), 1.5]})) == {"a": [None, 1.5]}


# -- clients -----------------------------------------------------------------------------


def test_closing_never_waits_for_a_client_that_does_not_read() -> None:
    ours, theirs = socket.socketpair()
    ours.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
    link = WebSocket(ours.makefile("rb"), ours.makefile("wb"), ours)
    stuck = threading.Thread(target=lambda: _swallow(link, b"x" * 8_000_000), daemon=True)
    stuck.start()
    time.sleep(0.2)
    assert stuck.is_alive(), "the writer holds the lock"
    started = time.monotonic()
    link.close(1008, "gone")
    assert time.monotonic() - started < 2
    stuck.join(timeout=5)
    assert not stuck.is_alive()
    theirs.close()


def test_a_client_over_the_send_limit_is_cut_off() -> None:
    ours, theirs = socket.socketpair()
    ours.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
    limit_sends(ours, 1)
    link = WebSocket(ours.makefile("rb"), ours.makefile("wb"), ours)
    ended = threading.Event()

    def read() -> None:
        with contextlib.suppress(WebSocketClosed):
            link.receive()
        ended.set()

    threading.Thread(target=read, daemon=True).start()
    with pytest.raises(WebSocketClosed):
        link.send_bytes(b"x" * 8_000_000)
    assert ended.wait(5), "the reader still waits for a client that was given up"
    theirs.settimeout(5)
    while theirs.recv(65536):
        pass  # ... and the client sees the end
    theirs.close()


def _swallow(link: WebSocket, data: bytes) -> None:
    try:
        link.send_bytes(data)
    except Exception:
        return


def test_an_idle_connection_does_not_eat_the_stop_budget(project_root: Path) -> None:
    chassis = build(project_root, **{"core.lifecycle.stop_timeout": 8.0})
    idle = [socket.create_connection(("127.0.0.1", port_of(chassis))) for _ in range(3)]
    time.sleep(0.2)
    started = time.monotonic()
    chassis.shutdown()
    took = time.monotonic() - started
    for link in idle:
        link.close()
    assert took < 2.5, f"the stop took {took:.2f}s"


# -- damaged files -----------------------------------------------------------------------


@pytest.mark.parametrize("content", ['{"users": [1]}', "[1, 2]", "[" * 50_000, ""])
def test_a_damaged_usage_note_locks_nobody_out(project_root: Path, content: str) -> None:
    chassis = build(project_root)
    try:
        token = chassis.users.add("ann", "admin")  # type: ignore[union-attr]
        chassis.users.usage.path.write_text(content, encoding="utf-8")  # type: ignore[union-attr]
        assert fetch(port_of(chassis), "GET", "/api/v1/status", token)[0] == 200
    finally:
        chassis.shutdown()


def test_a_damaged_limiter_file_is_reported_not_raised(project_root: Path) -> None:
    chassis = build(project_root)
    try:
        folder = Path(chassis.paths.durable_dir) / "limiters"
        folder.mkdir(parents=True, exist_ok=True)
        for number, text in enumerate(
            ('{"used": "x", "cooldown_until": "x"}', "[" * 50_000, '{"daily_budget": []}')
        ):
            (folder / f"bad{number}.json").write_text(text, encoding="utf-8")
        assert fetch(port_of(chassis), "GET", "/api/v1/status", owner(chassis))[0] == 200
    finally:
        chassis.shutdown()


def test_a_fault_in_a_core_route_is_answered(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chassis = build(project_root)

    def broken() -> Any:
        raise RuntimeError("/secret/path")

    try:
        monkeypatch.setattr(chassis.ipc, "status_snapshot", broken)
        answer = fetch(port_of(chassis), "GET", "/api/v1/status", owner(chassis))
        assert answer[0] == 500 and "RuntimeError" in str(answer[1])
        assert "/secret/path" not in str(answer[1])
        monkeypatch.undo()
        assert fetch(port_of(chassis), "GET", "/api/v1/status", owner(chassis))[0] == 200
    finally:
        chassis.shutdown()


def test_a_lock_file_that_failed_once_can_be_taken_later(tmp_path: Path) -> None:
    locks = NamedLockRegistry(tmp_path / "locks")
    (tmp_path / "locks").mkdir()
    (tmp_path / "locks" / "job.lock").mkdir()  # cannot be opened as a file
    with pytest.raises(OSError), locks.hold("job"):
        pass
    (tmp_path / "locks" / "job.lock").rmdir()
    with locks.hold("job", timeout=1):
        pass
