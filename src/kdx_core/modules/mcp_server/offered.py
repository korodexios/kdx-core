"""Which tools an agent is offered: the switch 'modules.mcp.tools_off' and what follows from it.

The switch narrows what an agent sees and may call over MCP, on stdio and over HTTP. It is no
permission: the same token still reaches the command through ``/api/v1/rpc``. A role is.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Any

from ...config.schema import ConfigField, ConfigKind
from ...kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity
from ...kernel.mcp import McpTool, tool_name
from ...kernel.users import role_rank

PROPOSAL_TOOL = "kdx_proposal_draft"
PROPOSAL_ROLE = "contributor"

TOOLS_OFF = ConfigField(
    "tools_off",
    kind=ConfigKind.LIST,
    default=[],
    description="MCP tools no agent is offered, by the names 'kdx mcp tools' lists.",
)


def names_off(config: Any) -> frozenset[str]:
    """Return the tools the project turned off; 'wiki search' means the tool wiki_search.

    'NAME: true' in place of a list counts as well: a slip in the file must not open a tool.
    """
    given = [*config.get_list("tools_off", []), *_as_mapping(config)]
    names = (str(name).strip() for name in given)
    return frozenset(tool_name(name) for name in names if name)


def _as_mapping(config: Any) -> list[str]:
    """Return the names written as 'NAME: value' under the key, whatever the value says."""
    keys = config.keys()
    return [key.removeprefix("tools_off.") for key in keys if key.startswith("tools_off.")]


def offered(tools: Iterable[McpTool], off: Collection[str]) -> list[McpTool]:
    """Return *tools* without those turned off: they are neither listed nor callable."""
    return [tool for tool in tools if tool.name not in off]


def instructions(off: Collection[str], role: str) -> str:
    """Return what the server tells an agent first; a tool it does not get is not mentioned."""
    parts = [
        "This server exposes a kdx chassis project. Every tool is one 'kdx' command; "
        "its description names the command, the module, and the role it needs. Read the "
        "resource kdx://playbook before changing the project and kdx://conventions for its "
        "rules."
    ]
    if "kdx_health" not in off:
        parts.append("Call kdx_health first to see what is loaded and whether a daemon runs.")
    parts.append(
        "A tool whose description says 'changes state' acts on the running system: confirm with "
        "the user before calling it. A failing tool returns isError with the command's own output; "
        "an exit code its description lists as a result (such as HELD) is not an error. "
        "Project knowledge lives in the wiki: read kdx://wiki/public"
        + (" (and kdx://wiki/internal)" if role_rank(role) >= role_rank("operator") else "")
        + ("." if "wiki_search" in off else " and use wiki_search before asking.")
    )
    if PROPOSAL_TOOL not in off and role_rank(role) >= role_rank(PROPOSAL_ROLE):
        parts.append(
            "When the kdx core itself lacks something many projects would need, call "
            f"{PROPOSAL_TOOL} instead of editing the core; it only saves a note outside the "
            "project, for the owner (never commit it)."
        )
    return " ".join(parts)


def switch_checks(
    config: Any, tools: Iterable[McpTool], module: str
) -> tuple[DiagnosticCheck, ...]:
    """Return doctor warnings: a name that is no tool (a typo hides nothing), and no list."""

    def warning(message: str, hint: str) -> DiagnosticCheck:
        return DiagnosticCheck(
            name="mcp-tools-off",
            message=message,
            severity=DiagnosticSeverity.WARNING,
            hint=hint,
            module=module,
        )

    checks = []
    if unknown := sorted(names_off(config) - {tool.name for tool in tools}):
        checks.append(
            warning(
                f"modules.mcp.tools_off names no tool of this project: {', '.join(unknown)}",
                "Take the names from 'kdx mcp tools --role admin'; a tool of a module that is "
                "not loaded is unknown too.",
            )
        )
    if _as_mapping(config):
        checks.append(
            warning(
                "modules.mcp.tools_off is no list; every name under it is turned off",
                "Write it as a list: tools_off: [NAME, NAME].",
            )
        )
    return tuple(checks)
