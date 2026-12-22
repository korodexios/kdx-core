"""The sign-in limiter slows password guessing per name and per address."""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.kernel import signin_limit
from kdx_core.kernel.signin_limit import FREE_TRIES, SignInLimiter
from kdx_core.kernel.user_passwords import set_password
from kdx_core.modules.web_console.password_login import PASSWORD_LOGIN_PATH

from .test_console_token import build, call


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _fail(
    limiter: SignInLimiter,
    times: int,
    name: str = "ann",
    address: str = "1.1.1.1",
    clock: Clock | None = None,
) -> None:
    """Make *times* wrong attempts; with a *clock* each one starts after the last wait."""
    for _ in range(times):
        limiter.begin(name, address)
        limiter.settle(name, address, ok=False)
        if clock is not None:
            clock.now += 1000


def test_free_tries_do_not_wait() -> None:
    limiter = SignInLimiter(Clock())
    _fail(limiter, FREE_TRIES)
    assert limiter.begin("ann", "1.1.1.1") == 0


def test_sixth_failure_waits_30_then_doubles() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, FREE_TRIES + 1)
    assert limiter.begin("ann", "1.1.1.1") == 30
    clock.now += 10
    assert limiter.begin("ann", "1.1.1.1") == 20
    clock.now += 20
    assert limiter.begin("ann", "1.1.1.1") == 0  # the seventh attempt
    assert limiter.begin("ann", "1.1.1.1") == 60


def test_wait_is_capped_at_900() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, FREE_TRIES + 30, clock=clock)
    clock.now -= 1000
    assert limiter.begin("ann", "1.1.1.1") == 900


def test_other_name_from_same_address_is_held() -> None:
    limiter = SignInLimiter(Clock())
    _fail(limiter, FREE_TRIES + 1)
    assert limiter.begin("bob", "1.1.1.1") == 30
    assert limiter.begin("bob", "2.2.2.2") == 0


def test_success_clears_name_but_not_address() -> None:
    limiter = SignInLimiter(Clock())
    _fail(limiter, FREE_TRIES)
    assert limiter.begin("ann", "1.1.1.1") == 0
    limiter.settle("ann", "1.1.1.1", ok=True)
    assert limiter.begin("ann", "2.2.2.2") == 0
    assert limiter.begin("bob", "1.1.1.1") == 0  # the address is at six again
    assert limiter.begin("ann", "1.1.1.1") == 30


def test_name_and_address_keys_do_not_collide() -> None:
    limiter = SignInLimiter(Clock())
    _fail(limiter, FREE_TRIES + 1, name="9.9.9.9", address="x")
    assert limiter.begin("other", "9.9.9.9") == 0


def test_table_is_bounded() -> None:
    limiter = SignInLimiter(Clock())
    for i in range(5000):
        limiter.begin(f"user{i}", f"addr{i}")
    assert limiter.tracked() == 4096


def test_quiet_hour_restarts_the_count() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, FREE_TRIES + 1)
    clock.now += 3601
    _fail(limiter, 1)
    assert limiter.begin("ann", "1.1.1.1") == 0


def test_many_failures_stay_capped_and_fast() -> None:
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, 10_000, clock=clock)
    clock.now -= 1000
    assert limiter.begin("ann", "1.1.1.1") == 900


def test_begin_counts_the_attempt_at_once_and_blocks_the_seventh() -> None:
    limiter = SignInLimiter(Clock())
    assert [limiter.begin("ann", "1.1.1.1") for _ in range(FREE_TRIES + 1)] == [0] * 6
    assert limiter.begin("ann", "1.1.1.1") == 30


def test_settle_ok_clears_the_name_and_withdraws_the_attempt_from_the_address() -> None:
    limiter = SignInLimiter(Clock())
    _fail(limiter, FREE_TRIES, "other", "1.1.1.1")
    assert limiter.begin("ann", "1.1.1.1") == 0  # the address is now at six, blocked
    limiter.settle("ann", "1.1.1.1", ok=True)
    assert limiter.begin("ann", "2.2.2.2") == 0, "the name starts clean"
    assert limiter.begin("other", "1.1.1.1") == 0, "the address is back at five"
    limiter.settle("other", "1.1.1.1", ok=False)
    assert limiter.begin("zed", "1.1.1.1") == 30, "failures stay counted"


def test_a_flood_of_new_keys_never_evicts_a_blocked_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signin_limit, "_TRACKED", 8)
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, FREE_TRIES + 1, "ann", "10.0.0.1")
    assert limiter.begin("ann", "10.0.0.2") > 0
    for number in range(200):  # each wrong try brings a new name and a new address
        name, address = f"guess-{number}", f"2001:db8::{number:x}"
        assert limiter.begin(name, address) == 0
        limiter.settle(name, address, ok=False)
    assert limiter.tracked() <= 8
    assert limiter.begin("ann", "2001:db8::ffff") > 0, "the blocked name is still remembered"
    assert limiter.begin("bob", "10.0.0.1") > 0, "the blocked address is still remembered"


def test_the_oldest_unblocked_key_makes_room(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signin_limit, "_TRACKED", 4)
    limiter = SignInLimiter(Clock())
    _fail(limiter, FREE_TRIES + 1, "ann", "10.0.0.1")  # two blocked keys, the oldest
    _fail(limiter, 1, "bob", "10.0.0.2")
    _fail(limiter, 1, "cid", "10.0.0.3")  # bob's two keys go, ann's stay
    _fail(limiter, FREE_TRIES - 1, "cid", "10.0.0.3")
    assert limiter.tracked() == 4
    assert limiter.begin("ann", "10.0.0.9") > 0
    assert limiter.begin("cid", "10.0.0.3") == 0, "cid's own count was kept: one free try left"


def test_a_table_full_of_blocked_keys_refuses_new_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signin_limit, "_TRACKED", 2)
    clock = Clock()
    limiter = SignInLimiter(clock)
    _fail(limiter, FREE_TRIES + 1, "ann", "10.0.0.1")
    wait = limiter.begin("bob", "10.0.0.2")
    assert 0 < wait <= 30, "a newcomer waits until a blocked key expires"
    assert limiter.tracked() == 2 and limiter.begin("ann", "10.0.0.1") > 0
    clock.now += 31  # ann's wait is over: her keys may make room now
    assert limiter.begin("bob", "10.0.0.2") == 0


def test_the_sign_in_route_answers_429_when_every_key_waits(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(signin_limit, "_TRACKED", 2)
    built = build(project_root, **{"core.ipc.trusted_proxies": ["127.0.0.1"]})
    try:
        assert built.ipc is not None and built.ipc.users is not None
        built.ipc.users.add("ann", "viewer")
        set_password(built.ipc.users, "ann", "correct horse battery")

        def login(name: str, address: str) -> int:
            body = {"name": name, "password": "not the password"}
            headers = {"X-Forwarded-For": address}
            return int(call(built, "POST", PASSWORD_LOGIN_PATH, headers, body)[0])

        assert [login("ann", "203.0.113.1") for _ in range(FREE_TRIES + 1)][-1] == 401
        assert login("bob", "203.0.113.2") == 429, "no room: the newcomer waits too"
    finally:
        built.shutdown()
