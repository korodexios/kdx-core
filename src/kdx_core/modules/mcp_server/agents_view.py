"""What the "AI agents" area of the GUI shows: GET /api/v1/mcp/agents.

One read-only answer with three parts, each drawn by a panel the module declares in its
``[ui]`` table: ``summary`` (how an agent connects and the most it may do), ``tools`` (what an
agent with that role sees) and ``clients`` (configuration to paste, per client). The terminal
twins are ``kdx mcp config`` and ``kdx mcp tools``. Nothing here runs a tool.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ...kernel.ipc import IpcRequest, IpcRoute
from .address import reach

AGENTS_PATH = "/api/v1/mcp/agents"


def _port(request: IpcRequest) -> int:
    """Return the port the page used to reach the daemon (its Host header), 0 when it names none."""
    headers = request.headers or {}
    host = next((str(v) for k, v in headers.items() if k.lower() == "host"), "")
    _, _, port = host.rpartition(":")
    return int(port) if port.isdigit() else 0


def agents_route(
    module: Any,
    clients: tuple[str, ...],
    client_configs: Callable[[Path, str, str], dict[str, Any]],
) -> IpcRoute:
    """Return the route; *module* is the MCP module (its config, role and tool set)."""

    def answer(request: IpcRequest) -> dict[str, Any]:
        context = module.require_context()
        role = module.ceiling()
        server = module.build_server(
            lambda _path, _argv: ("listing only", None, True), role=lambda: role, health=dict
        )
        listed = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = [
            {"name": tool["name"], "description": str(tool.get("description", "")).split("\n")[0]}
            for tool in listed["result"]["tools"]
        ]
        url, certificate = reach(context, _port(request))
        snippets = client_configs(Path(context.paths.root).resolve(), url, certificate)
        http = module.config.get_bool("http", True)
        return {
            "summary": {
                "stdio": "kdx mcp serve",
                "http": url if http else "off (modules.mcp.http)",
                **({"certificate": certificate} if http and certificate else {}),
                "role": role,
                "tools": len(tools),
            },
            "tools": tools,
            "clients": [{"client": name, "config": snippets[name]} for name in clients],
        }

    return IpcRoute(
        path=AGENTS_PATH,
        handler=answer,
        module=module.name,
        role="viewer",
        summary="how an AI agent connects over MCP, the tools it sees, client configuration",
    )
