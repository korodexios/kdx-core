"""Hardening phase 10: MCP over HTTP is capped at modules.mcp.role, like 'kdx mcp serve'."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from korodexios_core.kernel.chassis import Chassis, ChassisOptions
from korodexios_core.kernel.users import Caller
from korodexios_core.paths import AppPaths

from .test_mcp import post, rpc


def started(project_root: Path, **overrides: Any) -> Chassis:
    paths = AppPaths.discover(root=str(project_root), environ={})
    chassis = Chassis.create(
        ChassisOptions(
            home=paths.root,
            environ={},
            cli_overrides={
                "core.log.file_enabled": False,
                "core.ipc.enabled": True,
                "core.ipc.port": 0,
                **overrides,
            },
            install_signals=False,
        )
    )
    chassis.initialize()
    chassis.start(ipc=True)
    return chassis


def tool_names(chassis: Chassis) -> set[str]:
    base = chassis.ipc.discovery.base_url()  # type: ignore[union-attr]
    _, reply = post(base, rpc("tools/list"), chassis.ipc.discovery_token)  # type: ignore[union-attr]
    return {tool["name"] for tool in reply["result"]["tools"]}


def test_the_shared_admin_token_gets_no_danger_tools_by_default(project_root: Path) -> None:
    chassis = started(project_root)
    try:
        names = tool_names(chassis)
        assert "heartbeat_status" in names
        assert "backup_run" not in names
        base = chassis.ipc.discovery.base_url()  # type: ignore[union-attr]
        token = chassis.ipc.discovery_token  # type: ignore[union-attr]
        _, reply = post(base, rpc("tools/call", {"name": "backup_run", "arguments": {}}), token)
        assert "error" in reply or reply["result"]["isError"]
    finally:
        chassis.shutdown()


def test_modules_mcp_role_admin_opens_them_again(project_root: Path) -> None:
    chassis = started(project_root, **{"modules.mcp.role": "admin"})
    try:
        assert "backup_run" in tool_names(chassis)
    finally:
        chassis.shutdown()


def test_capped_never_raises_a_role() -> None:
    viewer = Caller("v", "viewer", "user")
    assert viewer.capped("admin") is viewer
    agent = Caller("o", "admin", "shared").capped("operator")
    assert (agent.name, agent.role, agent.source) == ("o", "operator", "shared")
    assert agent.holder == "admin"  # what the person may read stays (console_access.py)
