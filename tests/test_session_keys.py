"""The key that signs console sessions is replaced on its own, and nobody is signed out.

Before, data/session.key was one secret made once and kept forever. Now it is a key ring:
the newest key signs, a key is replaced after the level's days (standard 30), and the one
before keeps verifying while a session it signed may still be alive (idle window + a day).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import session_keys, ui_session
from kdx_core.kernel.users import UserStore
from kdx_core.modules.web_console.token_session import SESSION_PATH

from .test_console_token import TOKEN, build, call

DAY = 86_400


@pytest.fixture(autouse=True)
def _fresh_rings():  # type: ignore[no-untyped-def]
    session_keys.forget()
    yield
    session_keys.forget()


def test_the_ring_replaces_a_key_and_drops_it_after_the_overlap(tmp_path: Path) -> None:
    path = tmp_path / "session.key"
    first = session_keys.ring(path, rotate_days=30, keep_seconds=31 * DAY, clock=lambda: 0.0)
    assert len(first) == 1
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0
    assert first[0].hex() not in path.read_text(encoding="utf-8")  # stored encoded, as a ring
    assert len(json.loads(path.read_text(encoding="utf-8"))["keys"]) == 1
    same = session_keys.ring(path, rotate_days=30, keep_seconds=31 * DAY, clock=lambda: 29 * DAY)
    assert same == first, "not due yet"
    turned = session_keys.ring(
        path, rotate_days=30, keep_seconds=31 * DAY, clock=lambda: 30.0 * DAY
    )
    assert len(turned) == 2 and turned[1] == first[0] and turned[0] != first[0]
    session_keys.forget()  # another process reads the same ring
    assert session_keys.ring(path) == turned
    later = session_keys.ring(path, rotate_days=30, keep_seconds=31 * DAY, clock=lambda: 61.0 * DAY)
    assert first[0] not in later, "a key past its overlap is dropped"


class Clock:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.offset = 0.0
        real = time.time
        now = lambda: real() + self.offset  # noqa: E731
        monkeypatch.setattr(ui_session.time, "time", now)
        monkeypatch.setattr(session_keys.time, "time", now)

    def advance(self, days: float) -> None:
        self.offset += days * DAY


def _status(chassis: Any, pair: str) -> tuple[int, str]:
    status, _, response = call(chassis, "GET", "/api/v1/status", {"Cookie": pair})
    renewed = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
    return status, renewed or pair


def test_a_used_session_lives_across_key_changes(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chassis = build(project_root)
    try:
        clock = Clock(monkeypatch)
        status, _, response = call(chassis, "POST", SESSION_PATH, {"X-Kdx-Token": TOKEN}, {})
        pair = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
        users: UserStore = chassis.ipc.users  # type: ignore[union-attr]
        path = Path(users.path).with_name(ui_session.SECRET_FILE)
        seen: set[bytes] = set(session_keys.ring(path))
        for _ in range(6):  # used every 20 days for 120 days
            clock.advance(20)
            status, pair = _status(chassis, pair)
            assert status == 200, "replacing the key signed somebody out"
            seen.update(session_keys.ring(path))
        assert len(seen) >= 3, "the key was never replaced"
        assert len(session_keys.ring(path)) <= 2, "old keys pile up"
    finally:
        chassis.shutdown()
