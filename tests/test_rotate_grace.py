"""'kdx users rotate' keeps the old token working for a grace period, so n8n does not fall over.

Before, a rotation ended the old token at once: every client still holding it failed until
someone pasted the new one. Now the old token works 7 days (standard; strict 1 day), or what
--grace says; --now ends it at once (a leak). 'kdx users list' and 'kdx doctor' show the
pending old token and when it was last used.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel import users as users_module

from .test_console_token import build, call
from .test_ipc import base_args

DAY = 86_400


def _rotate(project_root: Path, capsys: Any, *extra: str) -> dict[str, Any]:
    capsys.readouterr()
    assert main([*base_args(project_root), "users", "rotate", "n8n", "--json", *extra]) == 0
    return dict(json.loads(capsys.readouterr().out))


def _ok(chassis: Any, token: str) -> bool:
    return call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": token})[0] == 200


def test_the_old_token_keeps_working_for_the_grace(
    project_root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    chassis = build(project_root)
    try:
        old = chassis.ipc.users.add("n8n", "operator")
        rotated = _rotate(project_root, capsys)
        new = rotated["token"]
        assert rotated["old_until"] == pytest.approx(time.time() + 7 * DAY, abs=60)
        assert _ok(chassis, old) and _ok(chassis, new)
        chassis.ipc.users.usage.flush()
        capsys.readouterr()
        assert main([*base_args(project_root), "users", "list", "--json"]) == 0
        row = json.loads(capsys.readouterr().out)["users"][0]
        assert row["old_until"] > time.time() and row["old_last_used"] > 0
        main([*base_args(project_root), "doctor"])
        assert "old token of n8n" in capsys.readouterr().out
        real = time.time
        monkeypatch.setattr(users_module.time, "time", lambda: real() + 8 * DAY)
        assert not _ok(chassis, old), "the grace ended"
        assert _ok(chassis, new)
    finally:
        chassis.shutdown()


def test_now_ends_the_old_token_at_once(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chassis = build(project_root)
    try:
        old = chassis.ipc.users.add("n8n", "operator")
        rotated = _rotate(project_root, capsys, "--now")
        assert rotated["old_until"] == 0
        assert not _ok(chassis, old) and _ok(chassis, rotated["token"])
        short = _rotate(project_root, capsys, "--grace", "2h")
        assert short["old_until"] == pytest.approx(time.time() + 7200, abs=60)
        assert _ok(chassis, rotated["token"])
    finally:
        chassis.shutdown()


def test_strict_keeps_the_old_token_one_day(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project_root / "kdx.local.yml").write_text(
        "core:\n  security:\n    level: strict\n", encoding="utf-8"
    )
    chassis = build(project_root)
    try:
        chassis.ipc.users.add("n8n", "operator")
        rotated = _rotate(project_root, capsys)
        assert rotated["old_until"] == pytest.approx(time.time() + DAY, abs=60)
    finally:
        chassis.shutdown()
