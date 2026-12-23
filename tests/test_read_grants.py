"""One right to read beside the role: 'kdx users grant NAME logs' (status, metrics, config)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.config.ui_fields import CONSOLE_ROLE_KEY
from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.console_access import APPLICATION_DOOR, may_read, through_door
from kdx_core.kernel.live_caller import LiveCaller
from kdx_core.kernel.read_grants import RIGHTS, clean_grants
from kdx_core.kernel.users import UserError, UserStore, caller_of

from .test_console_role import CONSOLE, add_shop, fetch, port_of, rpc
from .test_console_token import build

OPENS = {
    "status": {"/api/v1/status"},
    "logs": {"/api/v1/ui/logs"},
    "metrics": {"/metrics"},
    "config": {"/api/v1/ui/config", "/api/v1/ui/config/schema"},
}
TOOLS = {
    "status": "kdx_health",
    "logs": "kdx_logs",
    "metrics": "kdx_metrics",
    "config": "kdx_config",
}


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    add_shop(project_root)
    paths = {"core.modules.extra_paths": [str(project_root / "modules")]}
    built = build(project_root, **{CONSOLE_ROLE_KEY: "admin", **paths})
    yield built
    built.shutdown()


def watcher(
    chassis: Chassis, *rights: str, role: str = "viewer", only: tuple[str, ...] = ()
) -> str:
    assert isinstance(chassis.users, UserStore)
    token = chassis.users.add("watch", role, paths=only)
    chassis.users.update("watch", grants=clean_grants(list(rights)))
    return token


def ask(chassis: Chassis, token: str, method: str, params: dict[str, Any]) -> Any:
    call = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    status, body, _ = fetch(port_of(chassis), "POST", "/api/v1/mcp", token, call)
    assert status == 200
    return body["result"]


@pytest.mark.parametrize("right", RIGHTS)
def test_a_right_opens_its_own_reading_and_nothing_else(chassis: Chassis, right: str) -> None:
    token, port = watcher(chassis, right), port_of(chassis)
    for path in CONSOLE:
        status = fetch(port, "GET", path, token)[0]
        assert (status == 200) is (path in OPENS[right]), f"{path}: {status}"
    for path in OPENS[right]:
        assert fetch(port, "POST", path, token, {})[0] in (403, 405)


@pytest.mark.parametrize("right", RIGHTS)
def test_an_agent_gets_the_tool_of_the_right(chassis: Chassis, right: str) -> None:
    token = watcher(chassis, right)
    names = {tool["name"] for tool in ask(chassis, token, "tools/list", {})["tools"]}
    assert names == {"shop", TOOLS[right]}
    answer = ask(chassis, token, "tools/call", {"name": TOOLS[right], "arguments": {}})
    assert not answer.get("isError")
    other = "kdx_logs" if right != "logs" else "kdx_config"
    refused = fetch(
        port_of(chassis),
        "POST",
        "/api/v1/mcp",
        token,
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": other}},
    )[1]
    assert "error" in refused or refused["result"]["isError"]


def test_a_right_is_no_role(chassis: Chassis) -> None:
    token = watcher(chassis, *RIGHTS)
    assert rpc(chassis, token, "metrics")[0] == 403
    assert fetch(port_of(chassis), "POST", "/api/v1/reload", token, {})[0] == 403
    who = fetch(port_of(chassis), "GET", "/api/v1/whoami", token)[1]
    assert (who["role"], who["console"]) == ("viewer", False)
    assert who["grants"] == list(RIGHTS)
    assert "/api/v1/status" in who["can"] and "/api/v1/jobs" not in who["can"]


def test_the_limit_of_a_token_still_holds(chassis: Chassis) -> None:
    token, port = watcher(chassis, "metrics", "logs", only=("/metrics",)), port_of(chassis)
    assert fetch(port, "GET", "/metrics", token)[0] == 200
    assert fetch(port, "GET", "/api/v1/ui/logs", token)[0] == 403


def test_the_port_of_the_application_shows_none_of_it(chassis: Chassis) -> None:
    watcher(chassis, "logs")
    assert isinstance(chassis.users, UserStore)
    caller = caller_of(chassis.users.users()[0])
    assert may_read(caller, "/api/v1/ui/logs")
    assert not may_read(caller, "/api/v1/ui/logs", "POST")
    assert not may_read(None, "/api/v1/ui/logs")
    with through_door(APPLICATION_DOOR):
        assert not may_read(caller, "/api/v1/ui/logs")


def test_a_right_taken_away_reaches_an_open_connection(chassis: Chassis) -> None:
    watcher(chassis, "logs")
    users = chassis.users
    assert isinstance(users, UserStore)
    live = LiveCaller(caller_of(users.users()[0]), users)
    users.update("watch", grants=())
    caller = live.check()
    assert caller is not None and caller.grants == ()


def test_the_rights_are_kept_through_a_role_and_a_new_token(chassis: Chassis) -> None:
    watcher(chassis, "logs")
    users = chassis.users
    assert isinstance(users, UserStore)
    users.set_role("watch", "operator")
    users.rotate("watch")
    stored = UserStore(users.path).get("watch")
    assert stored is not None and stored.grants == ("logs",)


@pytest.mark.parametrize("bad", [["admin"], "logs", [1], {"logs": True}])
def test_a_right_nobody_knows_is_refused(bad: Any) -> None:
    with pytest.raises(UserError, match="status, logs, metrics, config"):
        clean_grants(bad)


def test_the_commands(
    project_root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def kdx(*argv: str) -> tuple[int, str]:
        capsys.readouterr()
        code = main(["--home", str(project_root), "--no-log-file", "--no-color", *argv])
        printed = capsys.readouterr()
        return code, printed.out + printed.err

    def stored() -> Any:
        return json.loads(kdx("users", "list", "--json")[1])["users"][0].get("grants")

    assert kdx("config", "set", CONSOLE_ROLE_KEY, "admin")[0] == 0
    assert kdx("users", "add", "watch", "--role", "viewer")[0] == 0
    assert stored() is None
    code, out = kdx("users", "grant", "watch", "metrics", "logs")
    assert code == 0 and "logs" in out
    assert stored() == ["logs", "metrics"]
    monkeypatch.setenv("KDX_CORE__CLI__WIDTH", "200")
    assert "application only, logs, metrics" in kdx("users", "list")[1]
    assert kdx("users", "revoke", "watch", "metrics")[0] == 0
    assert stored() == ["logs"]
    assert kdx("users", "revoke", "watch", "logs")[0] == 0
    assert stored() is None
    assert kdx("users", "grant", "watch", "everything")[0] != 0
    assert kdx("users", "grant", "nobody", "logs")[0] != 0


def test_a_right_the_token_cannot_use_is_said(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--home", str(project_root), "--no-log-file", "--no-color", "users"]
    assert main([*base, "add", "watch", "--role", "viewer", "--only", "/metrics"]) == 0
    capsys.readouterr()
    assert main([*base, "grant", "watch", "metrics"]) == 0
    assert "does not open" not in capsys.readouterr().out
    assert main([*base, "grant", "watch", "logs"]) == 0
    assert "does not open /api/v1/ui/logs" in capsys.readouterr().out
