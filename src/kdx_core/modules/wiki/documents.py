"""What the wiki offers AI agents over MCP: the index and the schema of each scope."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ...kernel.mcp import McpResource
from .pages import SCHEMA_NAME

SCOPES = ("public", "internal")
ROLES = {"public": "viewer", "internal": "operator"}
"""The internal wiki asks for the role every 'kdx wiki' command asks for."""


def wiki_resources(folder: Callable[[str], Path], index: Callable[[str], str]) -> list[McpResource]:
    """Return the documents of each scope that has a folder, read fresh every time."""
    resources = []
    for scope in SCOPES:
        directory = folder(scope)
        if not directory.is_dir():
            continue
        resources.append(
            McpResource(
                uri=f"kdx://wiki/{scope}",
                name=f"Wiki index ({scope})",
                description=f"Every {scope} wiki page with its summary, type and languages.",
                read=_reader(lambda scope=scope: index(scope)),
                role=ROLES[scope],
            )
        )
        schema = directory / SCHEMA_NAME
        if schema.is_file():
            resources.append(
                McpResource(
                    uri=f"kdx://wiki/{scope}/schema",
                    name=f"Wiki schema ({scope})",
                    description="The conventions of this wiki: read before writing a page.",
                    read=_reader(lambda path=schema: path.read_text(encoding="utf-8")),
                    role=ROLES[scope],
                )
            )
    return resources


def _reader(read: Any) -> Any:
    def call() -> str:
        return str(read())

    return call
