"""Hardening phase 15: a receiver can refuse a genuine webhook delivered twice in its window."""

from __future__ import annotations

import threading

from kdx_core.modules.webhooks.module import sign, verify
from kdx_core.modules.webhooks.replay import ReplayGuard

SECRET = "a-long-random-string"
BODY = b'{"delivery": "d-1", "event": "core.job.finished"}'


def test_a_replay_inside_the_window_is_refused() -> None:
    guard = ReplayGuard(window=300)
    stamp = "1000"
    signature = sign(SECRET, stamp, BODY)
    accepted = [
        verify(SECRET, stamp, BODY, signature, now=1010) and guard.check("d-1", stamp, now=1010)
        for _ in range(3)
    ]
    assert accepted == [True, False, False]
    assert guard.refused == 2


def test_other_deliveries_and_stale_or_odd_stamps() -> None:
    guard = ReplayGuard(window=300)
    assert guard.check("d-1", 1000, now=1000)
    assert guard.check("d-2", 1000, now=1000)
    assert not guard.check("d-3", 500, now=1000)  # older than the window
    assert not guard.check("d-4", "soon", now=1000)
    assert not guard.check("", 1000, now=1000)


def test_ids_are_forgotten_after_the_window_and_memory_is_bounded() -> None:
    guard = ReplayGuard(window=10, max_entries=3)
    for index in range(5):
        assert guard.check(f"d-{index}", 100, now=100)
    assert len(guard) == 3
    guard.check("late", 112, now=112)  # the first ids' windows have passed
    assert len(guard) == 1


def test_one_id_is_accepted_once_across_threads() -> None:
    guard = ReplayGuard()
    results: list[bool] = []
    lock = threading.Lock()

    def attempt() -> None:
        outcome = guard.check("same", 1000, now=1000)
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt) for _ in range(32)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(True) == 1 and len(results) == 32
