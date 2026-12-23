"""A document an AI agent may load over MCP, and who may."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .users import role_rank


@dataclass(frozen=True, slots=True)
class McpResource:
    """One readable document an agent may load into its context (rules, status, ...)."""

    uri: str
    name: str
    description: str
    read: Callable[[], str]
    mime_type: str = "text/markdown"
    role: str = "viewer"
    """The least role that may see and read the document."""

    def declaration(self) -> dict[str, Any]:
        """Return the entry 'resources/list' answers with."""
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


def visible_resources(resources: Iterable[McpResource], role: str) -> list[McpResource]:
    """Return the documents *role* may list and read; one that names no known role is closed."""
    rank = role_rank(role)
    return [item for item in resources if rank >= role_rank(item.role) >= 0]


__all__ = ["McpResource", "visible_resources"]
