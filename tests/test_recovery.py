"""After a full disk or a killed write the daemon recovers by itself, and a slow body ends."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from kdx_core.kernel import http_guard, ipc_retry
from kdx_core.kernel.ipc import IpcServer
from kdx_core.kernel.leftovers import sweep

from .test_ipc import HEALTH_PATH, http_call, ipc_chassis, make_server

# -- the control plane ---------------------------------------------------------------------


def test_a_control_plane_that_could_not_open_is_tried_again(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = [True]
    write = IpcServer._write_discovery
    stopped: list[int] = []

    def fails(server: IpcServer) -> None:
        if full[0]:
            stopped.append(int(server._servers[0].server_address[1]))
            raise OSError(28, "No space left on device")
        write(server)

    monkeypatch.setattr(IpcServer, "_write_discovery", fails)
    chassis = ipc_chassis(project_root)
    said: list[str] = []
    monkeypatch.setattr(chassis.logger, "warning", lambda text, **_fields: said.append(text))
    try:
        chassis.initialize()
        chassis.start()
        assert chassis.ipc is None
        with pytest.raises(OSError):  # the port it listened on is free again
            socket.create_connection(("127.0.0.1", stopped[0]), timeout=1).close()
        ipc_retry.retry(chassis)
        assert len(stopped) == 1, "not before its time"
        monkeypatch.setattr(ipc_retry, "RETRY_SECONDS", 0.0)
        chassis.ipc_retry_at = 0.0
        ipc_retry.retry(chassis)
        assert chassis.ipc is None and len(stopped) == 2
        assert len([line for line in said if "unavailable" in line]) == 1, "said once"
        full[0] = False
        chassis.run_forever(duration=0.05)  # the daemon's own loop asks
        assert chassis.ipc is not None and chassis.ipc_retry_at is None
        assert http_call(chassis.ipc.discovery.base_url(), HEALTH_PATH)[0] == 200  # type: ignore[union-attr]
    finally:
        chassis.shutdown()


def test_a_control_plane_nobody_wants_is_not_opened(project_root: Path) -> None:
    chassis = ipc_chassis(project_root)
    try:
        chassis.initialize()
        chassis.start(ipc=False)
        chassis.run_forever(duration=0.05)
        assert chassis.ipc is None
    finally:
        chassis.shutdown()


# -- files a killed write left ---------------------------------------------------------------


def test_only_old_files_of_dead_writers_are_removed(tmp_path: Path) -> None:
    child = subprocess.Popen([sys.executable, "-c", ""])
    child.wait()
    gone, data = child.pid, tmp_path / "data"
    (data / "ui").mkdir(parents=True)
    old = time.time() - 2 * 86400

    def make(path: Path, *, aged: bool = True) -> Path:
        path.write_text("x", encoding="utf-8")
        if aged:
            os.utime(path, (old, old))
        return path

    doomed = [
        make(tmp_path / f"kdx.local.yml.tmp.{gone}.1"),
        make(data / f"users.json.tmp.{gone}.77"),
        make(data / "ui" / f"prefs-ann.{gone}.5.tmp"),
    ]
    kept = [
        make(data / f"fresh.json.tmp.{gone}.1", aged=False),
        make(data / f"busy.json.tmp.{os.getpid()}.1"),
        make(data / "notes.tmp"),
        make(data / "users.json"),
        make(data / "ui" / "prefs-ann.json"),
    ]
    assert sorted(sweep(tmp_path, [data, data, tmp_path / "missing"])) == sorted(doomed)
    assert all(path.exists() for path in kept) and not any(path.exists() for path in doomed)


# -- a body that dribbles --------------------------------------------------------------------


def test_a_body_must_arrive_within_its_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(http_guard, "BODY_DEADLINE_SECONDS", 0.6)
    server, _ = make_server(tmp_path)
    try:
        found = server.discovery
        assert found is not None
        sock = socket.create_connection(("127.0.0.1", found.port), timeout=5)
        head = (
            "POST /api/v1/rpc HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            f"X-Kdx-Token: {found.token}\r\nContent-Length: 40\r\n\r\n"
        )
        sock.sendall(head.encode("ascii"))
        started = time.monotonic()
        sock.settimeout(0.1)
        answer = b""
        while time.monotonic() - started < 5 and not answer:
            try:
                sock.sendall(b" ")
                answer = sock.recv(4096)
            except TimeoutError:
                continue
        assert answer.startswith(b"HTTP/1.1 408") or answer.startswith(b"HTTP/1.0 408"), answer
        assert time.monotonic() - started < 3
        sock.settimeout(3)
        while sock.recv(4096):
            pass  # the connection ends after the answer
        sock.close()
    finally:
        server.stop()


def test_a_large_body_gets_more_time() -> None:
    small, large = http_guard.body_seconds(10), http_guard.body_seconds(10 * 1024 * 1024)
    assert small == pytest.approx(http_guard.BODY_DEADLINE_SECONDS, abs=0.1)
    assert large - small == pytest.approx(160, abs=1)  # 64 KiB a second is slow enough
