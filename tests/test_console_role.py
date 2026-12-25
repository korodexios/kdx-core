"""Who may see the console: every role x every built-in path x every core.ui.console_role.

The two tables below are written out on purpose. A new built-in route that is in neither fails
test_every_builtin_route_is_in_one_of_the_tables, so nobody can add one without deciding who
may read it.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import socket
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ipc import ROUTES, TOKEN_HEADER
from kdx_core.kernel.users import ROLES, Caller, UserStore, acting_as

from .test_console_token import TOKEN, build

CONSOLE = {  # path -> the role it needs by itself
    "/api/v1/status": "viewer",
    "/api/v1/jobs": "viewer",
    "/metrics": "viewer",
    "/api/v1/system/snapshot": "viewer",
    "/api/v1/ui/catalog": "viewer",
    "/api/v1/ui/logs": "viewer",
    "/api/v1/ui/config": "viewer",
    "/api/v1/ui/config/schema": "viewer",
    "/api/v1/ui/config/edit": "admin",
    "/api/v1/ui/manifest": "viewer",
    "/api/v1/ui/audit": "admin",
    "/api/v1/ui/users": "admin",
    "/api/v1/ui/setup-code": "admin",
    "/api/v1/mcp/agents": "viewer",
    "/api/v1/modules/reload": "admin",
    "/api/v1/queue": "viewer",
    "/api/v1/queue/cancel": "operator",
    "/api/v1/queue/retry": "operator",
    "/api/v1/insights": "admin",
    "/api/v1/insights/steps": "admin",
    "/api/v1/received": "admin",
    "/api/v1/received/message": "admin",
    "/api/v1/received/messages": "admin",
    "/api/v1/updates": "viewer",
    "/api/v1/updates/counts": "viewer",
    "/api/v1/updates/screen": "viewer",
    "/api/v1/backup/plan": "viewer",
    "/api/v1/backup/retention": "viewer",
}
APPLICATION = {
    "/health",
    "/api/v1/schema",
    "/api/v1/whoami",
    "/api/v1/rpc",
    "/api/v1/events",
    "/api/v1/mcp",
    "/api/v1/ws",
    "/api/v1/webhooks/inbound",
    "/api/v1/insights-in",
    "/api/v1/insights/message",
    "/api/v1/insights/page",
    "/api/v1/ui/client.js",
    "/api/v1/ui/events",
    "/api/v1/ui/i18n",
    "/api/v1/ui/login",
    "/api/v1/ui/login-code",
    "/api/v1/ui/markdown.js",
    "/api/v1/ui/password",
    "/api/v1/ui/password-login",
    "/api/v1/ui/prefs",
    "/api/v1/ui/session",
    "/api/v1/ui/setup",
    "/api/v1/ui/sign-in",
    "/api/v1/ui/theme",
    "/api/v1/ui/theme.css",
    "/api/v1/ui/token-policy",
    "/api/v1/ui/ui.css",
}
ADMIN_ANYWAY = {"/api/v1/reload", "/api/v1/shutdown"}  # the port hides them, their role is admin
READS_GET = (
    "/health",
    "/api/v1/schema",
    "/api/v1/whoami",
    "/api/v1/ui/i18n",
    "/api/v1/ui/prefs",
    "/api/v1/ui/sign-in",
    "/api/v1/ui/theme",
    "/api/v1/ui/token-policy",
)

SHOP = """
from kdx_core.kernel.cli_contract import CliCommand
from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcRoute
from kdx_core.kernel.mcp import McpResource


class Shop(Module):
    name = "shop"
    version = "1.0.0"
    description = "Sells pears."

    def register_cli(self, surface):
        def count(request):
            print("three pears")
            return 0
        surface.add_command(CliCommand(name="shop", help="Pears.", handler=count, role="viewer"))

    def ipc_routes(self):
        return (
            IpcRoute(path="/api/v1/shop/agent/box", handler=lambda r: {"box": 1}, module=self.name),
            IpcRoute(path="/api/v1/shop/stock", handler=lambda r: {"pears": 3}, module=self.name),
            IpcRoute(path="/api/v1/shop/admin", handler=lambda r: {}, module=self.name,
                     console=True),
        )

    def mcp_resources(self):
        return [McpResource(uri="shop://list", name="List", description="d", read=lambda: "pears")]


MODULE = Shop()
"""


def add_shop(project_root: Path) -> None:
    package = project_root / "modules" / "shop"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text(SHOP)


def fetch(
    port: int,
    method: str,
    path: str,
    token: str = "",
    body: Any = None,
    more: dict[str, str] | None = None,
) -> tuple[int, Any, dict[str, str]]:
    """Return (status, decoded body, headers) of one request to *port*."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {**({TOKEN_HEADER: token} if token else {}), **(more or {})}
    payload = None if body is None else json.dumps(body)
    if payload is not None:
        headers["Content-Type"] = "application/json"
    try:
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        kind = response.headers.get("Content-Type", "")
        if response.status == 200 and "event-stream" in kind:
            return 200, None, dict(response.headers)
        raw = response.read().decode("utf-8", "replace")
        data = json.loads(raw) if "json" in kind and raw else raw
        return response.status, data, dict(response.headers)
    finally:
        connection.close()


def port_of(chassis: Chassis) -> int:
    assert chassis.ipc is not None and chassis.ipc.discovery is not None
    return chassis.ipc.discovery.port


def people(chassis: Chassis) -> dict[str, str]:
    assert isinstance(chassis.users, UserStore)
    return {role: chassis.users.add(f"the-{role}", role) for role in ROLES}


def set_role(chassis: Chassis, value: str) -> None:
    """Write core.ui.console_role and reload: it applies without a restart."""
    assert chassis.paths.root is not None
    local = Path(chassis.paths.root) / "kdx.local.yml"
    local.write_text(f"core:\n  ui:\n    console_role: {value}\n", encoding="utf-8")
    chassis.reload_config()


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    add_shop(project_root)
    (project_root / "kdx.local.yml").write_text("{}\n", encoding="utf-8")
    built = build(project_root, **{"core.modules.extra_paths": [str(project_root / "modules")]})
    assert built.registry.get("shop") is not None
    yield built
    built.shutdown()


def test_every_builtin_route_is_in_one_of_the_tables(chassis: Chassis) -> None:
    assert chassis.ipc is not None
    routes = {r.path: r for r in chassis.ipc.module_routes() if r.module != "shop"}
    known = set(CONSOLE) | APPLICATION
    assert set(routes) | set(ROUTES) <= known | ADMIN_ANYWAY
    for path, route in routes.items():
        assert route.console is (path in CONSOLE), path


def test_the_table_of_roles_and_paths(chassis: Chassis) -> None:
    tokens, port = people(chassis), port_of(chassis)
    rank = {role: number for number, role in enumerate(ROLES)}
    for console_role in ROLES:
        set_role(chassis, console_role)
        for role, token in tokens.items():
            opened = rank[role] >= rank[console_role]
            for path, needed in CONSOLE.items():
                method = "POST" if path.endswith(("cancel", "retry", "reload", "edit")) else "GET"
                status, data, _ = fetch(port, method, path, token, {} if method == "POST" else None)
                if role == "admin" and path == "/api/v1/ui/setup-code":
                    continue  # not even an admin: only the owner's token (test_first_account.py)
                allowed = opened and rank[role] >= rank[needed]
                where = f"{role} {method} {path} with console_role {console_role}: {status}"
                assert (status not in (401, 403)) is allowed, where
                if not opened:
                    assert data["console_role"] == console_role, where
            for path in READS_GET:
                assert fetch(port, "GET", path, token)[0] == 200, f"{role} {path}"
            assert fetch(port, "GET", "/api/v1/shop/stock", token)[0] == 200
            shut = fetch(port, "GET", "/api/v1/shop/admin", token)[0]
            assert shut == (200 if opened else 403)
            _, me, _ = fetch(port, "GET", "/api/v1/whoami", token)
            assert me["console"] is opened
            assert ("/api/v1/status" in me["can"]) is opened
        assert fetch(port, "GET", "/api/v1/status")[0] == 401


def test_the_owner_token_always_reads(chassis: Chassis) -> None:
    set_role(chassis, "admin")
    assert fetch(port_of(chassis), "GET", "/api/v1/status", TOKEN)[0] == 200


def test_a_value_that_is_no_role_closes_the_console_to_all_but_admins(chassis: Chassis) -> None:
    tokens = people(chassis)
    set_role(chassis, "everyone")
    assert fetch(port_of(chassis), "GET", "/metrics", tokens["operator"])[0] == 403
    assert fetch(port_of(chassis), "GET", "/metrics", tokens["admin"])[0] == 200


@pytest.mark.parametrize(
    "path", ["/api/v1/status/", "/api/v1/status?x=1", "/metrics/", "//metrics", "/%6detrics"]
)
def test_another_spelling_of_a_path_is_no_way_round(chassis: Chassis, path: str) -> None:
    tokens = people(chassis)
    set_role(chassis, "admin")
    assert fetch(port_of(chassis), "GET", path, tokens["viewer"])[0] in (403, 404)
    assert fetch(port_of(chassis), "HEAD", path, tokens["viewer"])[0] in (403, 404, 405)


def rpc(chassis: Chassis, token: str, command: str, **more: Any) -> tuple[int, Any]:
    status, data, _ = fetch(
        port_of(chassis), "POST", "/api/v1/rpc", token, {"command": command, **more}
    )
    return status, data


def test_a_command_of_the_chassis_is_refused_over_rpc_and_as_a_job(chassis: Chassis) -> None:
    tokens = people(chassis)
    for command in ("system info", "metrics", "queue list"):
        assert rpc(chassis, tokens["operator"], command)[0] == 200, command
    set_role(chassis, "admin")
    for command in ("system info", "metrics", "queue list"):
        status, data = rpc(chassis, tokens["operator"], command)
        assert status == 403 and "console" in data["error"], command
        assert rpc(chassis, tokens["operator"], command, background=True)[0] == 403
    status, data = rpc(chassis, tokens["operator"], "shop")
    assert status == 200 and "three pears" in json.dumps(data)


def test_one_s_own_job_stays_readable_and_the_list_does_not(chassis: Chassis) -> None:
    tokens = people(chassis)
    set_role(chassis, "admin")
    status, data = rpc(chassis, tokens["operator"], "shop", background=True)
    assert status == 202
    job, port = data["job"]["id"], port_of(chassis)
    assert fetch(port, "GET", f"/api/v1/jobs?id={job}", tokens["operator"])[0] == 200
    assert fetch(port, "GET", f"/api/v1/jobs?id={job}", tokens["viewer"])[0] == 404
    assert fetch(port, "GET", "/api/v1/jobs?id=", tokens["operator"])[0] == 403
    assert fetch(port, "GET", "/api/v1/jobs?id=%20", tokens["operator"])[0] == 403


def mcp(chassis: Chassis, token: str, method: str, **params: Any) -> Any:
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    status, data, _ = fetch(port_of(chassis), "POST", "/api/v1/mcp", token, body)
    assert status == 200, data
    return data


def test_mcp_offers_below_the_role_only_what_the_project_does(chassis: Chassis) -> None:
    tokens = people(chassis)

    def names(role: str) -> set[str]:
        listed = mcp(chassis, tokens[role], "tools/list")
        return {tool["name"] for tool in listed["result"]["tools"]}

    assert {"kdx_health", "kdx_logs", "shop"} <= names("viewer")
    set_role(chassis, "admin")
    assert names("viewer") == names("operator") == {"shop"}
    assert {"kdx_health", "kdx_logs", "kdx_config", "kdx_metrics"} <= names("admin")
    for tool in ("kdx_health", "kdx_logs", "kdx_config", "kdx_metrics", "system_info"):
        answer = mcp(chassis, tokens["operator"], "tools/call", name=tool, arguments={})
        assert "error" in answer or answer["result"]["isError"], tool
    listed = mcp(chassis, tokens["viewer"], "resources/list")["result"]["resources"]
    assert [item["uri"] for item in listed] == ["shop://list"]


class Feed:
    """The event names one listener hears, read on a thread."""

    def __init__(self, port: int, path: str, token: str) -> None:
        self.names: list[str] = []
        self.ended = threading.Event()
        self._connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self._connection.request("GET", path, headers={TOKEN_HEADER: token})
        self._response = self._connection.getresponse()
        assert self._response.status == 200
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            while line := self._response.readline():
                if line.startswith(b"data: "):
                    self.names.append(json.loads(line[6:])["name"])
        except (OSError, ValueError, AttributeError):
            pass
        self.ended.set()

    def close(self) -> None:
        self._connection.close()


class Socket(Feed):
    """The same over the WebSocket, which also sends commands."""

    def __init__(self, port: int, token: str, cookie: str = "") -> None:
        self.names, self.replies = [], []
        self.ended = threading.Event()
        self.raw = socket.create_connection(("127.0.0.1", port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        lines = (
            "GET /api/v1/ws HTTP/1.1",
            f"Host: 127.0.0.1:{port}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
            f"Cookie: {cookie}" if cookie else f"{TOKEN_HEADER}: {token}",
        )
        self.raw.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        self.file = self.raw.makefile("rb")
        assert b"101" in self.file.readline()
        while self.file.readline().strip():
            pass
        threading.Thread(target=self._read, daemon=True).start()
        self.send({"type": "subscribe", "id": 1, "patterns": ["*"]})

    def send(self, message: dict[str, Any]) -> None:
        data, mask = json.dumps(message).encode(), os.urandom(4)
        head = bytes([0x81, 0x80 | len(data)]) + mask
        self.raw.sendall(head + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self) -> None:
        try:
            while head := self.file.read(2):
                size = head[1] & 0x7F
                if size == 126:
                    size = int.from_bytes(self.file.read(2), "big")
                body = self.file.read(size)
                if head[0] & 0x0F != 1:
                    break
                message = json.loads(body)
                if message.get("type") == "event":
                    self.names.append(message["name"])
                else:
                    self.replies.append(message)
        except (OSError, ValueError):
            pass
        self.ended.set()

    def close(self) -> None:
        self.raw.close()


def until(ready: Callable[[], Any], seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if ready():
            return True
        time.sleep(0.02)
    return bool(ready())


def listeners(chassis: Chassis, token: str) -> list[Feed]:
    port = port_of(chassis)
    opened: list[Feed] = [Feed(port, p, token) for p in ("/api/v1/events", "/api/v1/ui/events")]
    opened.append(Socket(port, token))
    return opened


def hears(chassis: Chassis, feeds: list[Feed], name: str, source: str | None) -> None:
    """Publish *name* until every listener is subscribed and heard it."""

    def heard() -> bool:
        chassis.bus.publish(name, {}, source=source)
        return all(name in feed.names for feed in feeds)

    assert until(heard), [feed.names for feed in feeds]


def test_below_the_role_a_feed_carries_only_the_project_s_events(chassis: Chassis) -> None:
    tokens = people(chassis)
    set_role(chassis, "admin")
    below, above = listeners(chassis, tokens["operator"]), listeners(chassis, tokens["admin"])
    try:
        hears(chassis, [*below, *above], "shop.sold", "shop")
        hears(chassis, below, "shop.counted", None)
        hidden = (
            ("core.job.finished", "chassis"),
            ("core.tick", "shop"),
            ("module.shop.failed", "shop"),
            ("ui.sign_in", "ui"),
            ("inbound.order", "webhooks"),
            ("stray", None),
            ("stray", "nobody"),
        )
        for name, source in hidden:
            chassis.bus.publish(name, {}, source=source)
        hears(chassis, [*below, *above], "shop.closed", "shop")
        for feed in below:
            assert {n.split(".")[0] for n in feed.names} == {"shop"}, feed.names
        for feed in above:
            assert {name for name, _ in hidden} <= set(feed.names)
    finally:
        for feed in [*below, *above]:
            feed.close()


def test_an_open_feed_follows_the_role_the_key_and_a_removal(chassis: Chassis) -> None:
    tokens, users = people(chassis), chassis.users
    assert users is not None
    feeds = listeners(chassis, tokens["operator"])
    try:
        hears(chassis, feeds, "core.first", "chassis")
        set_role(chassis, "admin")
        chassis.bus.publish("core.second", {}, source="chassis")
        hears(chassis, feeds, "shop.sold", "shop")
        assert all("core.second" not in feed.names for feed in feeds)
        users.update("the-operator", role="admin")
        hears(chassis, feeds, "core.third", "chassis")
        users.remove("the-operator")
        chassis.bus.publish("shop.last", {}, source="shop")
        assert until(lambda: all(feed.ended.is_set() for feed in feeds))
        assert all("shop.last" not in feed.names for feed in feeds)
    finally:
        for feed in feeds:
            feed.close()


def test_the_socket_refuses_a_command_of_the_chassis(chassis: Chassis) -> None:
    tokens = people(chassis)
    set_role(chassis, "admin")
    wire = Socket(port_of(chassis), tokens["operator"])
    try:
        wire.send({"type": "rpc", "id": 7, "command": "metrics"})
        assert until(lambda: any(r.get("id") == 7 for r in wire.replies))
        answer = next(r for r in wire.replies if r.get("id") == 7)
        assert "console" in json.dumps(answer) and "result" not in answer
    finally:
        wire.close()


def test_an_agent_of_an_admin_keeps_reading_under_its_ceiling() -> None:
    from kdx_core.kernel.console_access import reads_console

    agent = Caller("ada", "admin", "user").capped("operator")
    assert agent.role == "operator" and reads_console(agent, "admin")
    assert not reads_console(Caller("oto", "operator", "user").capped("viewer"), "admin")
    assert reads_console(None, "admin")  # a terminal on the daemon's machine
    with acting_as(agent):
        assert agent.capped("viewer").holder == "admin"
