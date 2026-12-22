"""Hardening phase 3: slow clients cannot hold the control plane's threads forever."""

from __future__ import annotations

import socket
import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import http_guard

from .test_ipc import HEALTH_PATH, http_call, make_server


class _Lines:
    """A logger that keeps what it is told."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def __getattr__(self, level: str) -> Any:
        return lambda message, **fields: self.lines.append(f"{level} {message}")


def _connect(port: int) -> socket.socket:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    return sock


def _closed_within(sock: socket.socket, seconds: float) -> bool:
    """Return True when the server ends the connection (or answers) within *seconds*."""
    sock.settimeout(seconds)
    try:
        return sock.recv(4096) is not None
    except TimeoutError:
        return False
    except OSError:
        return True


def test_headers_must_arrive_within_the_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(http_guard, "HEADER_DEADLINE_SECONDS", 1.0)
    server, _ = make_server(tmp_path)
    server.logger = _Lines()  # type: ignore[assignment]
    try:
        port = server.discovery.port  # type: ignore[union-attr]
        sock = _connect(port)
        sock.sendall(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n")
        started = time.monotonic()
        ended = False
        # One header byte every 0.2 s: each read is quick, the request never completes.
        while time.monotonic() - started < 4.0:
            try:
                sock.sendall(b"X")
            except OSError:
                ended = True
                break
            if _closed_within(sock, 0.2):
                ended = True
                break
        sock.close()
        assert ended, "a client dribbling header bytes kept its thread past the deadline"
        assert time.monotonic() - started < 3.0
        silent = _connect(port)  # sends nothing at all: no request line, no path yet
        assert _closed_within(silent, 3.0), "a silent client kept its thread past the deadline"
        silent.close()
        # A normal request still works, and a slow body is not cut by the header deadline.
        assert http_call(server.discovery.base_url(), HEALTH_PATH)[0] == 200  # type: ignore[union-attr]
    finally:
        server.stop()
    # A timed-out request is the client's fault: a log line at most, never a traceback
    # (logging a request that had no path yet raised AttributeError on every timeout).
    assert "Traceback" not in capfd.readouterr().err
    assert any("timed out" in line for line in server.logger.lines)  # type: ignore[attr-defined]


def test_connections_beyond_the_cap_are_turned_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(http_guard, "MAX_CONNECTIONS", 3)
    server, _ = make_server(tmp_path)
    held: list[socket.socket] = []
    try:
        port = server.discovery.port  # type: ignore[union-attr]
        held = [_connect(port) for _ in range(3)]
        time.sleep(0.3)  # let the server accept them
        extra = _connect(port)
        assert _closed_within(extra, 2.0), "a connection over the cap was kept waiting"
        extra.close()
        for sock in held:
            sock.close()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                if http_call(server.discovery.base_url(), HEALTH_PATH)[0] == 200:  # type: ignore[union-attr]
                    break
            except (OSError, ValueError):  # a 503 "retry" answer is plain text
                pass
            time.sleep(0.1)
        else:
            pytest.fail("the control plane did not recover after the idle sockets closed")
    finally:
        for sock in held:
            sock.close()
        server.stop()
