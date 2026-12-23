"""The MCP server of a caller who may not read the console: the project's own modules.

A right to read one thing (kernel/read_grants.py) adds its one tool.

Everything the chassis knows about itself - health, logs, configuration, metrics, its modules'
commands and the project's papers - belongs to the console (kernel/console_access.py).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from dataclasses import replace
from typing import Any

from ...exceptions import part_failures
from ...kernel.console_access import project_commands, project_modules, rights_here
from ...kernel.mcp import McpResource, McpServer, McpTool, ToolResult, command_tools
from ...kernel.read_grants import TOOL_OF
from ...kernel.users import Caller
from ...version import __version__
from .offered import offered

INSTRUCTIONS = (
    "Every tool is one command of this project; its description names the command and the role "
    "it needs. A tool whose description says 'changes state' acts on the running system: confirm "
    "with the user before calling it. A failing tool returns isError with the command's output."
)


def module_resources(records: Iterable[Any], logger: Any) -> list[McpResource]:
    """Return what the modules of *records* offer to read; one bad hook never hides the others."""
    items: list[McpResource] = []
    for record in records:
        hook = getattr(record.module, "mcp_resources", None)
        if not callable(hook):
            continue
        try:
            offered = hook()
        except part_failures() as exc:
            logger.warning("mcp_resources failed", module=record.spec.name, error=str(exc))
            continue
        items.extend(item for item in offered or () if isinstance(item, McpResource))
    return items


def application_server(
    registry: Any,
    run: Callable[[str, list[str]], ToolResult],
    role: Callable[[], str],
    logger: Any,
    off: Callable[[], Collection[str]],
) -> McpServer:
    """Return the server that offers only what the project's own modules do and document."""
    return McpServer(
        tools=lambda: offered(command_tools(project_commands(registry), run), off()),
        resources=lambda: module_resources(project_modules(registry), logger),
        name="kdx",
        version=__version__,
        instructions=INSTRUCTIONS,
        role=role,
    )


def with_reads(server: McpServer, caller: Caller | None, everything: McpServer) -> McpServer:
    """Return *server* with those tools of *everything* that a right of *caller* opens."""
    names = {TOOL_OF[right] for right in rights_here(caller)}

    def tools() -> list[McpTool]:
        return [*(tool for tool in everything.tools() if tool.name in names), *server.tools()]

    return replace(server, tools=tools)
