"""A console session extends itself while used and ends after a stretch without use.

Before, a kept session lived 400 days from sign-in whether used or not. Now it lives for the
level's idle window (standard 30 days, strict 7) and every use moves the end forward (at most
once a day, so most answers carry no new cookie). core.ipc.ui_token_ttl stays a hard ceiling
counted from the sign-in.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import ui_session
from kdx_core.modules.web_console.token_session import SESSION_PATH

from .test_console_token import TOKEN, build, call

DAY = 86_400


def _sign_in(chassis: Any) -> tuple[str, str]:
    status, _, response = call(chassis, "POST", SESSION_PATH, {"X-Kdx-Token": TOKEN}, {})
    assert status == 200
    line = response.getheader("Set-Cookie") or ""
    return line, line.split(";", 1)[0]


def _max_age(line: str) -> int:
    for part in line.split(";"):
        key, _, value = part.strip().partition("=")
        if key == "Max-Age":
            return int(value)
    return 0


class Clock:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.offset = 0.0
        real = time.time
        monkeypatch.setattr(ui_session.time, "time", lambda: real() + self.offset)

    def advance(self, days: float) -> None:
        self.offset += days * DAY


def _use(chassis: Any, pair: str) -> tuple[int, str]:
    status, _, response = call(chassis, "GET", "/api/v1/status", {"Cookie": pair})
    renewed = response.getheader("Set-Cookie") or ""
    return status, renewed


@pytest.fixture
def standard(project_root: Path):  # type: ignore[no-untyped-def]
    built = build(project_root)
    yield built
    built.shutdown()


def test_a_kept_session_lasts_the_idle_window_not_400_days(standard: Any) -> None:
    line, _ = _sign_in(standard)
    assert _max_age(line) == 30 * DAY


def test_use_extends_the_session_and_idleness_ends_it(
    standard: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock(monkeypatch)
    _, pair = _sign_in(standard)
    status, renewed = _use(standard, pair)
    assert status == 200 and not renewed, "a fresh session needs no new cookie on every answer"
    for _ in range(5):  # used every 20 days for 100 days: still signed in
        clock.advance(20)
        status, renewed = _use(standard, pair)
        assert status == 200 and renewed, "a used session is extended"
        assert _max_age(renewed) == 30 * DAY and "HttpOnly" in renewed
        pair = renewed.split(";", 1)[0]
    clock.advance(31)
    assert _use(standard, pair)[0] == 401, "31 days without use ends the session"


def test_strict_keeps_sessions_shorter(project_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chassis = build(project_root, **{"core.security.level": "strict"})
    try:
        clock = Clock(monkeypatch)
        line, pair = _sign_in(chassis)
        assert _max_age(line) == 7 * DAY
        clock.advance(8)
        assert _use(chassis, pair)[0] == 401
    finally:
        chassis.shutdown()


def test_the_ttl_ceiling_still_ends_a_used_session(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chassis = build(project_root, **{"core.ipc.ui_token_ttl": "3d"})
    try:
        clock = Clock(monkeypatch)
        line, pair = _sign_in(chassis)
        assert _max_age(line) == 3 * DAY
        clock.advance(2)
        status, renewed = _use(chassis, pair)
        assert status == 200
        if renewed:  # renewing never passes the ceiling counted from the sign-in
            assert _max_age(renewed) <= DAY + 60
            pair = renewed.split(";", 1)[0]
        clock.advance(1.1)
        assert _use(chassis, pair)[0] == 401
    finally:
        chassis.shutdown()


def test_a_renewed_session_cannot_be_altered(
    standard: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock(monkeypatch)
    _, pair = _sign_in(standard)
    clock.advance(2)
    _, renewed = _use(standard, pair)
    name, _, value = renewed.split(";", 1)[0].partition("=")
    parts = value.split(".")
    started = parts[2]
    parts[2] = str(int(started) + 99 * DAY)  # pretend a later sign-in to dodge the ceiling
    assert _use(standard, f"{name}={'.'.join(parts)}")[0] == 401
