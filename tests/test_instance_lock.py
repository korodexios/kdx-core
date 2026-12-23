"""Cross-platform single-instance lock: one daemon per chassis root."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kdx_core.exceptions import InstanceLockError
from kdx_core.kernel.instance_lock import InstanceLock, LockHolder, pid_alive


def test_pid_alive_accepts_self_and_rejects_garbage() -> None:
    assert pid_alive(os.getpid()) is True
    assert pid_alive(0) is False
    assert pid_alive(-1) is False
    assert pid_alive(999_999_999) is False


def test_pid_alive_routes_to_the_windows_probe_on_win32(monkeypatch: pytest.MonkeyPatch) -> None:
    """On win32 pid_alive must not trust os.kill, which cannot see a dead PID.

    Regression: a dead high PID used to read as live on Windows because os.kill
    raised a bare OSError that the POSIX handler answered 'True' to. The fix
    routes win32 to the OpenProcess probe, so this test proves the dispatch and
    that the probe's answer (dead -> False) is what flows out.
    """
    import kdx_core.kernel.instance_lock as il

    monkeypatch.setattr(il.sys, "platform", "win32")
    seen: dict[str, object] = {}

    def fake_probe(pid: int) -> bool:
        seen["pid"] = pid
        return False  # stand in for OpenProcess finding no such process

    monkeypatch.setattr(il, "_pid_alive_windows", fake_probe)
    assert pid_alive(4242) is False
    assert seen == {"pid": 4242}, "the win32 branch must answer, not os.kill"
    # non-positive pids short-circuit before the platform probe
    assert pid_alive(0) is False
    assert pid_alive(-3) is False


def test_holder_shape_and_liveness() -> None:
    holder = LockHolder(pid=os.getpid(), label="kdx", host="127.0.0.1", port=18123)
    assert holder.is_alive is True
    assert holder.describe() == f"pid {os.getpid()} (kdx) at 127.0.0.1:18123"
    payload = holder.as_dict()
    assert payload["pid"] == os.getpid()
    assert payload["port"] == 18123
    assert LockHolder.from_mapping(payload).host == "127.0.0.1"
    assert LockHolder.from_mapping({}).pid == 0
    assert LockHolder(pid=0).describe() == "pid 0 (chassis)"
    assert LockHolder(pid=0).is_alive is False
    assert LockHolder(pid=0, started_at=1.0).uptime() > 0
    assert LockHolder(pid=0).uptime() == 0.0


def test_acquire_release_cycle(tmp_path: Path) -> None:
    path = tmp_path / "chassis.lock"
    lock = InstanceLock(path, metadata={"label": "kdx", "port": 18123})
    assert lock.held is False
    lock.acquire()
    assert lock.held is True
    assert path.exists()
    holder = lock.holder()
    assert holder is not None and holder.pid == os.getpid()
    assert holder is not None and holder.label == "kdx"
    assert lock.is_stale() is False
    assert lock.update({"label": "kdx", "port": 8124}) is lock
    assert "held by this process" in lock.describe()
    payload = lock.as_dict()
    assert payload["path"] == str(path)
    assert payload["held"] is True
    assert payload["holder"]["port"] == 8124
    lock.release()
    assert lock.held is False
    assert lock.holder() is None
    assert path.read_text(encoding="utf-8") == ""
    assert lock.update({"label": "kdx"}) is lock
    lock.release()


def test_second_holder_is_rejected_by_name(tmp_path: Path) -> None:
    path = tmp_path / "chassis.lock"
    first = InstanceLock(path, metadata={"label": "first"})
    first.acquire()
    second = InstanceLock(path, metadata={"label": "second"})
    with pytest.raises(InstanceLockError) as captured:
        second.acquire()
    message = captured.value.message
    assert str(path.parent) in message
    assert "first" in message
    assert captured.value.hint
    first.release()


def test_stale_metadata_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "chassis.lock"
    path.write_text(
        json.dumps({"pid": 999_999_999, "label": "ghost", "started_at": 1.0}),
        encoding="utf-8",
    )
    lock = InstanceLock(path)
    assert lock.is_stale() is True
    holder = lock.holder()
    assert holder is not None and holder.is_alive is False
    assert holder is not None and "ghost" in holder.describe()
    lock.acquire()
    assert lock.holder() is not None and lock.holder().pid == os.getpid()
    lock.release()


def test_dead_pid_stale_lock_is_taken_over_cleanly(tmp_path: Path) -> None:
    """A lock left behind by a killed daemon is adopted, not treated as a failure.

    The file still carries the old daemon JSON, but its PID is gone and the OS
    lock is free: acquire succeeds, the payload is rewritten to this process, and
    the lock is reported as held and fresh.
    """
    path = tmp_path / "chassis.lock"
    path.write_text(
        json.dumps({"pid": 999_999_999, "label": "killed", "started_at": 1.0}),
        encoding="utf-8",
    )
    lock = InstanceLock(path, metadata={"label": "fresh", "port": 8124})
    assert lock.is_stale() is True, "the pre-acquire scan still sees the dead owner"
    lock.acquire()
    assert lock.held is True
    holder = lock.holder()
    assert holder is not None and holder.pid == os.getpid()
    assert holder is not None and holder.label == "fresh"
    assert holder is not None and holder.is_alive is True
    assert lock.is_stale() is False, "the stale claim is gone once the payload is ours"
    lock.release()
    assert lock.held is False


def test_garbage_metadata_is_survivable(tmp_path: Path) -> None:
    path = tmp_path / "chassis.lock"
    path.write_text("not json at all", encoding="utf-8")
    lock = InstanceLock(path)
    assert lock.holder() is None
    assert lock.is_stale() is False
    lock.acquire()
    lock.release()


def test_context_manager_releases_the_lock(tmp_path: Path) -> None:
    path = tmp_path / "chassis.lock"
    with InstanceLock(path, metadata={"label": "scoped"}) as lock:
        assert lock.held is True
        assert "chassis.lock" in str(lock)
    assert lock.held is False
    assert path.exists()


def test_lock_survives_a_second_process(tmp_path: Path) -> None:
    """A real second process cannot take the lock while the first holds it."""
    script = (
        "import sys;"
        "from kdx_core.kernel.instance_lock import InstanceLock;"
        "lock = InstanceLock(sys.argv[1], metadata={'label': 'second'});"
        "lock.acquire();"
        "print('acquired')"
    )
    path = tmp_path / "chassis.lock"
    lock = InstanceLock(path, metadata={"label": "first"})
    lock.acquire()
    blocked = subprocess.run(
        [sys.executable, "-c", script, str(path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert blocked.returncode != 0
    assert "InstanceLockError" in blocked.stderr
    assert "first" in blocked.stderr
    lock.release()
    free = subprocess.run(
        [sys.executable, "-c", script, str(path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert free.returncode == 0, free.stderr
    assert free.stdout.strip() == "acquired"


def test_lock_creates_its_directory(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "state" / "chassis.lock"
    with InstanceLock(path) as lock:
        assert path.exists()
        assert lock.holder() is not None


def test_another_process_can_read_who_holds_the_lock(tmp_path: Path) -> None:
    """Review 2026-11-08, R5: the lock must not cover the payload, or `kdx doctor` sees "free"."""
    import subprocess
    import sys

    path = tmp_path / "chassis.lock"
    lock = InstanceLock(path, metadata={"label": "owner", "port": 1})
    lock.acquire()
    try:
        script = (
            "import sys\n"
            "from pathlib import Path\n"
            "from kdx_core.kernel.instance_lock import InstanceLock, InstanceLockError\n"
            "other = InstanceLock(Path(sys.argv[1]))\n"
            "holder = other.holder()\n"
            "print(holder.label if holder else 'NONE', holder.pid if holder else 0)\n"
            "print(other.describe())\n"
            "try:\n"
            "    other.acquire()\n"
            "    print('ACQUIRED')\n"
            "except InstanceLockError:\n"
            "    print('REFUSED')\n"
        )
        done = subprocess.run(
            [sys.executable, "-c", script, str(path)], capture_output=True, text=True, timeout=60
        )
    finally:
        lock.release()
    lines = done.stdout.splitlines()
    assert lines[0] == f"owner {os.getpid()}", done.stdout + done.stderr
    assert "held by" in lines[1] and lines[2] == "REFUSED"


@pytest.mark.windows
@pytest.mark.skipif(sys.platform != "win32", reason="msvcrt exists only on Windows")
def test_a_blocking_windows_lock_waits_past_msvcrt_ten_tries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import msvcrt  # type: ignore[import-not-found,unused-ignore]

    from kdx_core.kernel import instance_lock

    busy = {"left": 15}  # LK_LOCK would have raised after ten
    real = msvcrt.locking

    def locking(descriptor: int, mode: int, size: int) -> None:
        if mode == msvcrt.LK_NBLCK and busy["left"]:
            busy["left"] -= 1
            raise OSError("busy")
        real(descriptor, mode, size)

    monkeypatch.setattr(msvcrt, "locking", locking)
    monkeypatch.setattr(instance_lock.time, "sleep", lambda seconds: None)
    target = tmp_path / "lock"
    descriptor = os.open(target, os.O_RDWR | os.O_CREAT)
    try:
        instance_lock.lock_descriptor(descriptor, block=True)
        assert busy["left"] == 0
        instance_lock.unlock_descriptor(descriptor)
        busy["left"] = 1
        with pytest.raises(OSError):
            instance_lock.lock_descriptor(descriptor)  # the default never waits
    finally:
        os.close(descriptor)


def test_a_process_that_ended_is_not_alive_while_its_parent_holds_it() -> None:
    """Windows opens an ended process as long as somebody has a handle, as Popen does here."""
    with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as child:
        assert pid_alive(child.pid)
        child.communicate(b"\n")
        assert not pid_alive(child.pid)
