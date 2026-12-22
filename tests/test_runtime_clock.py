"""Slots and signals when the clocks part ways, and what a stop and a full disk leave behind."""

from __future__ import annotations

import json
import os
import random
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from kdx_core.fsio import atomic_write_text
from kdx_core.kernel import ipc, txn, txn_files
from kdx_core.kernel.async_runtime import AsyncRuntime
from kdx_core.kernel.audit import AuditLog
from kdx_core.kernel.calendar import parse_spec
from kdx_core.kernel.discovery_file import Announcement
from kdx_core.kernel.process_group import end_group, group_flags
from kdx_core.kernel.scheduler import TaskScheduler
from kdx_core.kernel.signals import SignalCoordinator
from kdx_core.kernel.txn import TransactionManager, TxnOp
from kdx_core.kernel.ui_prefs import PrefsStore

from .test_console_role import until
from .test_console_token import build

NIGHT = datetime(2026, 5, 5, 22, 0).timestamp()
HOUR = 3600.0


def scheduler_at(wall: float) -> tuple[TaskScheduler, dict[str, float]]:
    now = {"mono": 100.0, "wall": wall}
    made = TaskScheduler(
        clock=lambda: now["mono"], wall_clock=lambda: now["wall"], rng=random.Random(1)
    )
    made.start(threaded=False)
    return made, now


@pytest.mark.parametrize("jump", [8 * HOUR, -6 * HOUR, 72 * HOUR])
def test_a_slot_follows_the_wall_clock(jump: float) -> None:
    scheduler, now = scheduler_at(NIGHT)
    ran: list[float] = []
    scheduler.schedule_at("03:00", lambda: ran.append(now["wall"]))
    now["wall"] += jump  # a suspend or a corrected date: the monotonic clock did not move
    for _ in range(60 * 20):  # twenty hours, minute by minute
        scheduler.run_due()
        now["wall"] += 60
        now["mono"] += 60
    slot = datetime.fromtimestamp(ran[0])
    if jump > 5 * HOUR:  # slept through 03:00: runs on waking
        assert ran[0] == NIGHT + jump
    else:
        assert (slot.hour, slot.minute) == (3, 0)
    assert len(ran) == len({datetime.fromtimestamp(at).date() for at in ran})


@pytest.mark.parametrize("days", [3, 365])
def test_a_clock_set_back_silences_nothing(days: int) -> None:
    scheduler, now = scheduler_at(NIGHT)
    ran: list[float] = []
    scheduler.schedule_at("03:00", lambda: ran.append(now["mono"]))
    now["wall"] -= days * 24 * HOUR
    start = now["mono"]
    for _ in range(24 * 60 // 5 * 2):
        scheduler.run_due()
        now["wall"] += 300
        now["mono"] += 300
    assert len(ran) == 2 and ran[0] - start <= 24 * HOUR


def test_a_small_step_back_repeats_no_slot() -> None:
    scheduler, now = scheduler_at(NIGHT)
    ran: list[float] = []
    scheduler.schedule_at("03:00", lambda: ran.append(now["wall"]))
    while not ran:
        scheduler.run_due()
        now["wall"] += 60
        now["mono"] += 60
    now["wall"] -= 600
    for _ in range(60):
        scheduler.run_due()
        now["wall"] += 60
        now["mono"] += 60
    assert len(ran) == 1


def test_the_rarest_rule_has_a_next_day() -> None:
    after = datetime(2018, 12, 31, 12, 0).timestamp()
    slot = datetime.fromtimestamp(parse_spec("mon,31 03:00").next_after(after))
    assert slot > datetime.fromtimestamp(after)
    for name in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"):
        for day in (29, 30, 31):
            spec = parse_spec(f"{name},{day} 03:00")
            for year in range(2016, 2030):
                spec.next_after(datetime(year, 1, 31, 12, 0).timestamp())


class Log:
    """A logger that notes in which state it was called."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def info(self, text: str, **_fields: Any) -> None:
        self.lines.append(text)

    warning = debug = info


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="needs SIGHUP")
def test_a_signal_handler_never_logs_itself() -> None:
    log = Log()
    signals = SignalCoordinator(log)  # type: ignore[arg-type]
    signals.install()
    try:
        os.kill(os.getpid(), signal.SIGHUP)
        assert until(lambda: signals.reload_requested)
        assert not [line for line in log.lines if "reload requested" in line]
        signals.wait(0.01)
        assert [line for line in log.lines if "reload requested" in line]
    finally:
        signals.uninstall()


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_a_group_member_that_ignores_the_polite_end_is_killed(tmp_path: Path) -> None:
    note = tmp_path / "pid"
    stubborn = (
        "import signal,time,os,pathlib; signal.signal(signal.SIGTERM, signal.SIG_IGN);"
        f"pathlib.Path({str(note)!r}).write_text(str(os.getpid())); time.sleep(60)"
    )
    leader = subprocess.Popen(
        [
            sys.executable,
            "-c",
            f"import subprocess,sys; subprocess.run([sys.executable,'-c',{stubborn!r}])",
        ],
        **group_flags(),
    )
    assert until(lambda: note.is_file() and note.read_text() != "")
    child = int(note.read_text())
    end_group(leader, grace=0.5)

    def gone() -> bool:
        try:
            state = Path(f"/proc/{child}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            return True
        return state == "Z"

    assert until(gone)


def test_an_async_loop_that_is_stuck_does_not_break_the_shutdown() -> None:
    runtime = AsyncRuntime(shutdown_timeout=0.1)
    runtime.start()

    async def blocks() -> None:
        time.sleep(1.5)

    runtime.submit(blocks())
    time.sleep(0.2)
    runtime.stop()  # raised "Cannot close a running event loop"


def test_an_undo_that_stopped_half_way_is_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    for name in ("a", "b"):
        (root / name).write_text("old")
    manager = TransactionManager(root, tmp_path / "journal")
    receipt = manager.run([TxnOp.write("a", "new"), TxnOp.write("b", "new")])
    real, calls = txn_files.put_back, []

    def fails_once(*args: Any) -> None:
        calls.append(args)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        real(*args)

    monkeypatch.setattr(txn, "put_back", fails_once)
    with pytest.raises(OSError):
        manager.undo(receipt.txn_id)
    assert {(root / name).read_text() for name in "ab"} == {"old", "new"}
    assert [item.action for item in manager.recover()] == ["undone"]
    assert {(root / name).read_text() for name in "ab"} == {"old"}


def test_recovery_leaves_a_file_edited_since_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "a").write_text("old")
    manager = TransactionManager(root, tmp_path / "journal")
    receipt = manager.run([TxnOp.write("a", "new")])

    def full(*_args: Any) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(txn, "put_back", full)
        with pytest.raises(OSError):
            manager.undo(receipt.txn_id)
    (root / "a").write_text("by hand")
    assert [item.action for item in manager.recover()] == ["failed"]
    assert (root / "a").read_text() == "by hand"


def test_a_torn_audit_record_does_not_take_the_next_one_along(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    path.write_text('{"action": "whole"}\n{"action": "to', encoding="utf-8")
    log = AuditLog(path)
    log.record("next", caller=None, outcome="ok")
    log.record("last", caller=None, outcome="ok")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4 and [json.loads(line)["action"] for line in lines[2:]] == [
        "next",
        "last",
    ]


def test_a_stop_leaves_another_daemon_s_announcement_alone(project_root: Path) -> None:
    chassis = build(project_root)
    path = chassis.paths.state_dir / ipc.DISCOVERY_NAME
    other = {**json.loads(path.read_text(encoding="utf-8")), "pid": os.getppid()}
    atomic_write_text(path, json.dumps(other))
    chassis.shutdown()
    assert path.is_file()


def test_a_second_daemon_gives_the_announcement_back(tmp_path: Path) -> None:
    path = tmp_path / ipc.DISCOVERY_NAME
    with socket.create_server(("127.0.0.1", 0)) as first:
        port = first.getsockname()[1]
        first_one = ipc.IpcDiscovery(os.getppid(), "127.0.0.1", port, "t", 1.0, path)
        path.write_text(json.dumps(first_one.as_dict()), encoding="utf-8")
        second = Announcement(path)
        second.write(ipc.IpcDiscovery(os.getpid(), "127.0.0.1", 9, "u", 2.0, path))
        assert ipc.IpcDiscovery.load(path).pid == os.getpid()  # type: ignore[union-attr]
        second.withdraw()
        assert ipc.IpcDiscovery.load(path).pid == os.getppid()  # type: ignore[union-attr]
        second.write(ipc.IpcDiscovery(os.getpid(), "127.0.0.1", 9, "u", 2.0, path))
    second.withdraw()  # the first one is gone by now
    assert not path.exists()


def test_a_damaged_vault_is_said_at_start(
    project_root: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    (project_root / "kdx.yml").write_text("core: {}\n", encoding="utf-8")
    (project_root / "kdx.local.vault").write_text("{ broken", encoding="utf-8")
    chassis = build(project_root)
    chassis.shutdown()
    said = "".join(capfd.readouterr())
    assert "sealed settings are missing" in said and "None" not in said.split("sealed settings")[1]


@pytest.mark.parametrize(
    "content", [b"\xff\xfe\x00", b"[" * 50_000, b"{"], ids=["bytes", "deep", "cut"]
)
def test_damaged_preferences_are_set_aside(tmp_path: Path, content: bytes) -> None:
    store = PrefsStore(tmp_path)
    path = store.path_for("ann")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    assert store.load("ann")
    assert path.with_suffix(".bad").read_bytes() == content


def test_the_memory_fallback_knows_its_units(monkeypatch: pytest.MonkeyPatch) -> None:
    from kdx_core.kernel import process_memory

    monkeypatch.setattr(process_memory, "STATM", Path("/nowhere"))
    monkeypatch.setattr(process_memory, "_ru_maxrss", lambda: 30_000)
    monkeypatch.setattr(process_memory, "IS_LINUX", True)
    assert process_memory.process_memory()["rss_bytes"] == 30_000 * 1024
    monkeypatch.setattr(process_memory, "IS_LINUX", False)
    assert process_memory.process_memory()["rss_bytes"] == 30_000
