"""The documents of the core an agent reads over MCP: how to work, the rules, the contract."""

from __future__ import annotations

from functools import partial

from ...cli.conventions import conventions_text
from ...cli.guide import guide_text
from ...cli.playbook import agent_playbook
from ...kernel.mcp import McpResource


def guide_resources() -> list[McpResource]:
    """Return the core's whole contract and its command reference ('kdx guide')."""
    return [
        McpResource(
            uri="kdx://core/guide",
            name="Core guide",
            description="The whole contract of the installed core. Long: read it for API detail.",
            read=partial(guide_text, "agents"),
        ),
        McpResource(
            uri="kdx://core/cli",
            name="Core command reference",
            description="Every kdx command, flag and core setting of the installed core. Long.",
            read=partial(guide_text, "cli"),
        ),
    ]


def core_resources() -> list[McpResource]:
    """Return every document that is the same in each project on this core."""
    return [
        McpResource(
            uri="kdx://playbook",
            name="Agent playbook",
            description="How an AI agent works in a project built on the chassis.",
            read=agent_playbook,
        ),
        McpResource(
            uri="kdx://conventions",
            name="Conventions",
            description="The rules every project on the chassis follows.",
            read=conventions_text,
        ),
        *guide_resources(),
    ]
