"""The limiter forgets expired keys first, never a blocked one; 429s and idle users are audited.

M2 (final review of 0.11.0): a flood of fresh names or addresses must not push out a blocked
key, and keys whose quiet hour has passed are worth nothing and are forgotten. T6: a refused
(429) attempt is audited, as one summary line per minute, not one line per request. M4: a user
switched off for idleness is refused at sign-in with the reason and the command that wakes them.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from korodexios_core.kernel import signin_limit
from korodexios_core.kernel.audit import AUDIT_FILE_NAME, read_audit
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.signin_limit import FREE_TRIES, QUIET_RESET, SignInLimiter
from korodexios_core.kernel.user_passwords import set_password
from korodexios_core.modules.web_console.password_login import PASSWORD_LOGIN_PATH

from .test_console_token import build, call

PASSWORD = "correct horse battery"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _fail(limiter: SignInLimiter, times: int, name: str, address: str) -> None:
    for _ in range(times):
        limiter.begin(name, address)
        limiter.settle(name, address, ok=False)


def test_keys_past_their_quiet_hour_are_forgotten() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, 2, "ann", "10.0.0.1")
    assert limiter.tracked() == 2
    clock.now += QUIET_RESET + 1
    _fail(limiter, 1, "bob", "10.0.0.2")
    assert limiter.tracked() == 2, "ann's two expired keys are gone, bob's two remain"


def test_a_full_size_flood_never_frees_a_blocked_name() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, FREE_TRIES + 1, "ann", "10.0.0.1")
    for number in range(signin_limit._TRACKED + 1000):
        clock.now += 0.001  # the whole flood stays inside ann's 30 s wait
        name, address = f"guess-{number}", f"2001:db8::{number:x}"
        if limiter.begin(name, address) == 0:
            limiter.settle(name, address, ok=False)
    assert limiter.tracked() <= signin_limit._TRACKED
    assert limiter.begin("ann", "2001:db8:1::1") > 0, "the blocked name is still remembered"
    assert limiter.begin("bob", "10.0.0.1") > 0, "the blocked address is still remembered"


def test_refusals_are_reported_once_then_as_a_summary_per_minute() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    assert limiter.refused("ui.sign_in") == 1, "the first refusal is reported at once"
    assert [limiter.refused("ui.sign_in") for _ in range(50)] == [0] * 50
    assert limiter.refused("ui.setup") == 1, "each route keeps its own summary"
    clock.now += 61
    assert limiter.refused("ui.sign_in") == 51, "the next line carries the quiet ones"
    assert limiter.refused("ui.sign_in") == 0


# -- through the sign-in route ------------------------------------------------------------


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    assert built.ipc is not None and built.ipc.users is not None
    built.ipc.users.add("alice", "operator")
    set_password(built.ipc.users, "alice", PASSWORD)
    yield built
    built.shutdown()


def _login(chassis: Chassis, name: str, password: str) -> tuple[int, dict[str, Any]]:
    status, body, _ = call(
        chassis, "POST", PASSWORD_LOGIN_PATH, {}, {"name": name, "password": password}
    )
    return status, body


def _audit(chassis: Chassis, outcome: str) -> list[dict[str, Any]]:
    path = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    return [e for e in read_audit(path, limit=1000) if e.get("outcome") == outcome]


def test_a_burst_of_429s_is_one_audit_line(
    chassis: Chassis, monkeypatch: pytest.MonkeyPatch
) -> None:
    codes = [_login(chassis, "alice", "wrong-password-x")[0] for _ in range(FREE_TRIES + 12)]
    assert codes[FREE_TRIES + 1 :] == [429] * 11, codes
    [line] = _audit(chassis, "too many wrong tries")
    assert line["action"] == "ui.sign_in" and line["detail"]["user"] == "alice"
    assert line["detail"]["refused"] == 1 and line["address"]
    monkeypatch.setattr(signin_limit, "REPORT_EVERY", 0.0)  # as if a minute had passed
    assert _login(chassis, "nobody-here", "wrong-password-x")[0] == 429
    second = _audit(chassis, "too many wrong tries")[-1]
    assert second["detail"] == {"user": "?", "refused": 11}, "the quiet ones, summed"


def test_an_idle_user_is_refused_at_sign_in_with_the_reason(chassis: Chassis) -> None:
    assert chassis.ipc is not None and chassis.ipc.users is not None
    days = int(chassis.ipc.token_sleep_days)
    assert days > 0
    chassis.ipc.users.update("alice", created_at=time.time() - (days + 1) * 86_400)
    status, body = _login(chassis, "alice", PASSWORD)
    assert status == 403, body
    assert "without use" in body["error"] and body["days"] == days
    assert body["hint"] == "an admin switches it on again: kdx users enable NAME"
    assert _audit(chassis, "switched off: unused too long")
    chassis.ipc.users.enable("alice")
    assert _login(chassis, "alice", PASSWORD)[0] == 200


def test_an_idle_user_with_a_wrong_password_gets_the_plain_401(chassis: Chassis) -> None:
    assert chassis.ipc is not None and chassis.ipc.users is not None
    days = int(chassis.ipc.token_sleep_days)
    chassis.ipc.users.update("alice", created_at=time.time() - (days + 1) * 86_400)
    status, body = _login(chassis, "alice", "wrong-password-x")
    assert status == 401 and "days" not in body, "nothing about the account without its password"
