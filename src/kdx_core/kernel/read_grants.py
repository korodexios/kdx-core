"""Rights to read one thing of the console, given to a person or an agent beside the role.

``core.ui.console_role`` opens the whole console or none of it. A program that only watches the
logs needs neither the console nor a role that may act, so 'kdx users grant NAME logs' adds one
right to read. It opens the routes and the MCP tool below, with GET alone; it never raises the
role, it does not lift the limit of a token (token_paths.py), and the application's own port
(core.ui.port) shows none of it. Who asks: :func:`~.console_access.may_read`.
"""

from __future__ import annotations

from typing import Any, Final

from .ipc_paths import STATUS_PATH
from .user_names import UserError

ROUTES_OF: Final[dict[str, tuple[str, ...]]] = {
    "status": (STATUS_PATH,),
    "logs": ("/api/v1/ui/logs",),
    "metrics": ("/metrics",),
    "config": ("/api/v1/ui/config", "/api/v1/ui/config/schema"),
}
TOOL_OF: Final[dict[str, str]] = {
    "status": "kdx_health",
    "logs": "kdx_logs",
    "metrics": "kdx_metrics",
    "config": "kdx_config",
}
RIGHTS: Final[tuple[str, ...]] = tuple(ROUTES_OF)


def clean_grants(items: Any) -> tuple[str, ...]:
    """Return *items* as rights, each once and in one order; UserError for an unknown one."""
    known = isinstance(items, list | tuple) and all(item in RIGHTS for item in items)
    if not known:
        raise UserError(f"rights are a list of {', '.join(RIGHTS)}, not {str(items)[:80]!r}")
    return tuple(right for right in RIGHTS if right in items)
