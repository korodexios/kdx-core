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

from korodexios_core.kernel import signin_limit, signin_refusals
from korodexios_core.kernel.audit import AUDIT_FILE_NAME, read_audit
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.signin_limit import FREE_TRIES, QUIET_RESET, SignInLimiter
from korodexios_core.kernel.signin_refusals import RefusalLog, RefusalReport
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


def test_refusals_are_reported_at_once_then_summed_per_person_when_the_minute_ends() -> None:
    clock = Clock()
    log = RefusalLog(clock)
    seen: list[RefusalReport] = []
    log.reporter = seen.append
    log.refused("ui.sign_in", "alice", "10.0.0.1")
    assert [r.detail() for r in seen] == [
        {"refused": 1, "by": [{"user": "alice", "address": "10.0.0.1", "refused": 1}]}
    ], "the first refusal is reported at once"
    for _ in range(50):
        log.refused("ui.sign_in", "alice", "10.0.0.1")
    for _ in range(5):
        log.refused("ui.sign_in", "?", "10.0.0.2")
    log.refused("ui.setup", "?", "10.0.0.3")
    assert len(seen) == 2, "quiet inside the minute; each route has its own window"
    clock.now += signin_refusals.REPORT_EVERY
    log.flush_due()  # any later call writes what the minute held
    summary = seen[2]
    assert summary.route == "ui.sign_in" and summary.refused == 55
    assert summary.by == (("alice", "10.0.0.1", 50), ("?", "10.0.0.2", 5))
    assert summary.address() == "", "two addresses: the line names none of its own"
    log.refused("ui.sign_in", "bob", "10.0.0.4")
    assert seen[-1].by == (("bob", "10.0.0.4", 1),), "a new window opens with a line at once"


def test_closing_writes_every_open_count() -> None:
    clock = Clock()
    log = RefusalLog(clock)
    seen: list[RefusalReport] = []
    log.reporter = seen.append
    for _ in range(34):
        log.refused("ui.sign_in", "dora", "10.0.0.9")
    log.close()
    assert sum(r.refused for r in seen) == 34 and {r.by[0][0] for r in seen} == {"dora"}
    log.close()
    assert sum(r.refused for r in seen) == 34, "nothing is written twice"


def test_a_summary_names_at_most_ten_pairs_and_counts_the_rest() -> None:
    clock = Clock()
    log = RefusalLog(clock)
    seen: list[RefusalReport] = []
    log.reporter = seen.append
    log.refused("ui.sign_in", "first", "10.0.0.1")
    for number in range(30):
        log.refused("ui.sign_in", "?", f"2001:db8::{number:x}")
    log.close()
    summary = seen[-1]
    assert len(summary.by) == signin_refusals.NAMED and summary.others == 20
    assert summary.refused == 30 and summary.detail()["others"] == 20


def test_a_right_password_keeps_the_table_in_the_order_of_the_last_change() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, 2, "ann", "10.0.0.1")
    clock.now = 2000.0
    limiter.begin("ann", "10.0.0.1")  # ann's attempt starts (scrypt runs) ...
    clock.now = 2001.0
    _fail(limiter, 1, "bob", "10.0.0.2")  # ... bob fails meanwhile ...
    clock.now = 2002.0
    limiter.settle("ann", "10.0.0.1", ok=True)  # ... then ann's password turns out right
    stamps = [last for _, _, last in limiter._table.values()]
    assert stamps == sorted(stamps), limiter._table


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


def test_a_burst_of_429s_is_counted_whole_and_under_the_right_people(
    chassis: Chassis, monkeypatch: pytest.MonkeyPatch
) -> None:
    codes = [_login(chassis, "alice", "wrong-password-x")[0] for _ in range(FREE_TRIES + 12)]
    assert codes[FREE_TRIES + 1 :] == [429] * 11, codes
    [line] = _audit(chassis, "too many wrong tries")
    assert line["action"] == "ui.sign_in" and line["address"]
    assert line["detail"]["refused"] == 1 and line["detail"]["by"][0]["user"] == "alice"
    monkeypatch.setattr(signin_refusals, "REPORT_EVERY", 0.0)  # as if the minute had ended
    assert _login(chassis, "nobody-here", "wrong-password-x")[0] == 429
    lines = _audit(chassis, "too many wrong tries")
    by = [(b["user"], b["refused"]) for line in lines[1:] for b in line["detail"]["by"]]
    assert ("alice", 10) in by and ("?", 1) in by, lines
    assert sum(line["detail"]["refused"] for line in lines) == 12, "every 429 is counted once"


def test_the_last_429s_reach_the_audit_log_when_the_daemon_stops(project_root: Path) -> None:
    built = build(project_root)
    assert built.ipc is not None and built.ipc.users is not None
    built.ipc.users.add("dora", "viewer")
    set_password(built.ipc.users, "dora", PASSWORD)
    codes = [_login(built, "dora", "wrong-password-x")[0] for _ in range(40)]
    built.shutdown()
    lines = _audit(built, "too many wrong tries")
    assert sum(line["detail"]["refused"] for line in lines) == codes.count(429) == 34, lines
    assert {b["user"] for line in lines for b in line["detail"]["by"]} == {"dora"}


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
