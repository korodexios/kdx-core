"""Hardening phase 1: a remote caller may name only themself in 'kdx ui ... --user'."""

from __future__ import annotations

import contextlib
import json
import os
import shlex
from pathlib import Path

import pytest

from kdx_core.kernel.ipc import DISCOVERY_NAME
from kdx_core.kernel.users import Caller, acting_as

from .test_ipc import ipc_chassis

BUTTON = json.dumps({"buttons": [{"id": "refresh", "label": "Refresh", "command": "backup run"}]})


@pytest.fixture
def chassis(project_root: Path):  # type: ignore[no-untyped-def]
    built = ipc_chassis(project_root)
    built.initialize()
    yield built
    built.shutdown()


def _owner_buttons(chassis) -> list[object]:  # type: ignore[no-untyped-def]
    console = chassis.registry.get("web_console").module
    return list(console.prefs.load("owner")["buttons"])


@pytest.mark.parametrize(
    "command",
    [
        f"ui prefs patch --user owner {BUTTON!r}",
        "ui prefs show --user owner",
        "ui prefs reset --user owner",
        "ui look --user owner --accent #ff0000",
        "ui layout show --user owner",
        "ui menu --user owner --favorite a/b",
    ],
)
def test_an_operator_cannot_touch_another_users_prefs(chassis, command: str) -> None:  # type: ignore[no-untyped-def]
    with acting_as(Caller("mallory", "operator", "user")), pytest.raises(PermissionError):
        chassis.dispatch_rpc(command.split(" ", 4)[0], {"argv": _argv(command)})
    assert _owner_buttons(chassis) == []


def _argv(command: str) -> list[str]:
    return shlex.split(command)[1:]


def test_own_name_and_admin_still_work(chassis) -> None:  # type: ignore[no-untyped-def]
    with acting_as(Caller("mallory", "operator", "user")):
        result = chassis.dispatch_rpc("ui", {"argv": ["prefs", "show", "--user", "mallory"]})
        assert result["exit_code"] == 0
    with acting_as(Caller("carol", "admin", "user")):
        result = chassis.dispatch_rpc("ui", {"argv": ["prefs", "patch", "--user", "owner", BUTTON]})
        assert result["exit_code"] == 0
    assert _owner_buttons(chassis)[0]["id"] == "refresh"  # type: ignore[index]


def test_the_opener_does_not_hand_out_the_admin_token(chassis, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """'kdx ui' printed the console URL with the shared token: an operator became admin."""
    state = chassis.paths.state_dir
    state.mkdir(parents=True, exist_ok=True)
    discovery = {
        "pid": os.getpid(),
        "host": "127.0.0.1",
        "port": 1,
        "token": "admin-secret",
        "started_at": 0.0,
    }
    (state / DISCOVERY_NAME).write_text(json.dumps(discovery), encoding="utf-8")
    console = chassis.registry.get("web_console").module
    monkeypatch.setattr(console, "opener", lambda url: False)
    leaked = ""
    with acting_as(Caller("mallory", "operator", "user")), contextlib.suppress(PermissionError):
        leaked = json.dumps(chassis.dispatch_rpc("ui", {"argv": ["--no-browser"]}))
    assert "admin-secret" not in leaked
    with acting_as(Caller("carol", "admin", "user")), pytest.raises(PermissionError):
        chassis.dispatch_rpc("ui", {"argv": ["--no-browser"]})
