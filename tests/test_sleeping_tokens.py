"""A user token nobody used for the level's days switches itself off; 'kdx users enable' wakes it.

Before, a token handed to a script or a person who left worked forever. Now a token unused
for 90 days (standard; strict 30, basic never) is refused, 'kdx doctor' warns two weeks ahead
and names the sleeping ones, and 'kdx users enable NAME' counts as a fresh use.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel import caller_check
from kdx_core.security.level import POLICIES

from .test_console_token import build, call
from .test_ipc import base_args

DAY = 86_400


def _age(chassis: Any, name: str, days: float) -> None:
    """Pretend *name* was made and last used *days* ago."""
    store = chassis.ipc.users
    path = Path(store.path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for item in data["users"]:
        if item["name"] == name:
            item["created_at"] = time.time() - days * DAY
    path.write_text(json.dumps(data), encoding="utf-8")


def test_an_unused_token_falls_asleep_and_wakes_with_enable(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chassis = build(project_root)
    try:
        store = chassis.ipc.users
        token = store.add("cron", "operator")
        assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": token})[0] == 200
        store.usage.flush()
        _age(chassis, "cron", 80)
        # used just now: the use counts, not the age
        assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": token})[0] == 200
        sleeper = store.add("sleeper", "viewer")
        _age(chassis, "sleeper", 91)
        assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": sleeper})[0] == 401
        soon = store.add("soon", "viewer")
        _age(chassis, "soon", 85)
        capsys.readouterr()
        main([*base_args(project_root), "doctor"])
        report = capsys.readouterr().out
        assert "sleeper" in report and "kdx users enable sleeper" in report
        assert "soon" in report  # warned before it happens
        assert main([*base_args(project_root), "users", "enable", "sleeper"]) == 0
        assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": sleeper})[0] == 200
        assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": soon})[0] == 200
    finally:
        chassis.shutdown()


def test_basic_never_switches_tokens_off(project_root: Path) -> None:
    assert POLICIES["basic"].token_sleep_days == 0
    chassis = build(project_root, **{"core.security.level": "basic"})
    try:
        token = chassis.ipc.users.add("old", "viewer")
        _age(chassis, "old", 900)
        assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": token})[0] == 200
    finally:
        chassis.shutdown()


def test_strict_sleeps_after_thirty_days(project_root: Path) -> None:
    chassis = build(project_root, **{"core.security.level": "strict"})
    try:
        token = chassis.ipc.users.add("old", "viewer")
        _age(chassis, "old", 31)
        assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": token})[0] == 401
    finally:
        chassis.shutdown()


def test_the_check_reads_no_file_per_request(project_root: Path, monkeypatch: Any) -> None:
    chassis = build(project_root)
    try:
        token = chassis.ipc.users.add("busy", "viewer")
        reads: list[int] = []
        usage = chassis.ipc.users.usage
        real = usage._read_file
        monkeypatch.setattr(usage, "_read_file", lambda: reads.append(1) or real())
        for _ in range(10):
            assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": token})[0] == 200
        assert len(reads) <= 1
        assert caller_check is not None
    finally:
        chassis.shutdown()
