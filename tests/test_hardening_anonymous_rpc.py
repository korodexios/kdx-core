"""Hardening phase 6: an anonymous control-plane request cannot run commands through a module."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

from kdx_core.kernel.ipc import IpcRequest, IpcRoute
from kdx_core.kernel.users import Caller, acting_as

from .test_console_token import TOKEN, build, call


def test_an_open_route_cannot_run_commands_for_an_anonymous_caller(project_root: Path) -> None:
    chassis = build(project_root)
    ran: list[Any] = []

    def careless(request: IpcRequest) -> Any:
        # a project route that forgot to check request.caller before delegating
        try:
            ran.append(chassis.dispatch_rpc("heartbeat status", {"argv": ["--json"]}))
        except PermissionError as exc:
            return 403, {"error": str(exc)}
        return {"ran": True}

    try:
        chassis.register_ipc_route(
            IpcRoute(path="/api/v1/careless", handler=careless, methods=("POST",), auth=False)
        )
        status, body, _ = call(chassis, "POST", "/api/v1/careless")
        assert status == 403 and not ran, "an anonymous request ran a command with full rights"
        assert "signed-in" in body["error"]
        # a caller that presented a token still runs what its role allows
        status, _, _ = call(chassis, "POST", "/api/v1/careless", {"X-Kdx-Token": TOKEN})
        assert status == 200 and ran
    finally:
        chassis.shutdown()


def test_local_calls_without_a_caller_still_run(project_root: Path) -> None:
    chassis = build(project_root)
    try:
        assert chassis.dispatch_rpc("heartbeat status")["exit_code"] == 0
        with acting_as(Caller("v", "viewer", "user")), contextlib.suppress(PermissionError):
            chassis.dispatch_rpc("heartbeat status")
    finally:
        chassis.shutdown()
