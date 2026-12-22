"""'kdx users list' shows when and from where each token was last used, written in batches.

Before, nothing recorded a token's use, so a forgotten n8n token or a token of someone who
left looked exactly like one used every minute. Now each request by a named user is noted in
memory and written to data/users.seen.json at most once a minute (and at exit).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.token_usage import USAGE_FILE_NAME, UsageLog

from .test_console_token import build, call
from .test_ipc import base_args


@pytest.fixture
def chassis(project_root: Path):  # type: ignore[no-untyped-def]
    built = build(project_root)
    yield built
    built.shutdown()


def test_a_request_is_noted_without_touching_the_disk(chassis: Any) -> None:
    store = chassis.ipc.users
    token = store.add("n8n-ops", "operator")
    path = Path(store.path).with_name(USAGE_FILE_NAME)
    for _ in range(20):
        assert call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": token})[0] == 200
    assert not path.exists(), "a request waited for a disk write"
    seen = store.usage.usage()["n8n-ops"]
    assert seen.at > 0 and seen.address == "127.0.0.1"
    store.usage.flush()
    written = json.loads(path.read_text(encoding="utf-8"))["users"]["n8n-ops"]
    assert written["from"] == "127.0.0.1" and written["at"] == pytest.approx(seen.at, abs=0.01)
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0


def test_users_list_shows_the_last_use(
    chassis: Any, project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = chassis.ipc.users
    token = store.add("vera", "viewer")
    store.add("idle", "viewer")
    call(chassis, "GET", "/api/v1/status", {"X-Kdx-Token": token})
    store.usage.flush()
    capsys.readouterr()
    assert main([*base_args(project_root), "users", "list", "--json"]) == 0
    users = {item["name"]: item for item in json.loads(capsys.readouterr().out)["users"]}
    assert users["vera"]["last_used"] > 0 and users["vera"]["last_from"] == "127.0.0.1"
    assert users["idle"]["last_used"] == 0
    assert main([*base_args(project_root), "users", "list"]) == 0
    table = capsys.readouterr().out
    assert "127.0.0.1" in table and "last used" in table


def test_two_processes_merge_their_notes(tmp_path: Path) -> None:
    path = tmp_path / USAGE_FILE_NAME
    one = UsageLog(path, clock=lambda: 100.0)
    two = UsageLog(path, clock=lambda: 200.0)
    one.note("a", "10.0.0.1")
    two.note("a", "10.0.0.2")
    two.note("b", "10.0.0.3")
    two.flush()
    one.flush()  # older: must not overwrite the newer use
    seen = UsageLog(path).usage()
    assert seen["a"].at == 200.0 and seen["a"].address == "10.0.0.2"
    assert seen["b"].address == "10.0.0.3"
