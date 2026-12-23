"""The check every control-plane request passes before a route looks at the caller's role.

Two limits meet here, so no route, mount or feed can forget one: a token limited to some paths
(token_paths.py) and who may see the console, by role and by port (console_access.py).
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from ..config.ui_fields import HOME_KEY, home_problem
from .console_access import APPLICATION_DOOR, CONSOLE_DOOR, current_door, may_read, reads_console
from .ipc_paths import CONSOLE_ROUTES, JOBS_PATH, RELOAD_PATH, SHUTDOWN_PATH
from .ipc_wire import normalize_route_path
from .token_paths import opens
from .users import Caller

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .ipc import IpcServer

UI_PREFIX: Final[str] = "/ui"
_ACTS: Final[frozenset[str]] = frozenset({RELOAD_PATH, SHUTDOWN_PATH})
"""Console routes that need the admin role anyway: only the port is asked about them here."""


@dataclass(frozen=True, slots=True)
class Refusal:
    """The answer to a request that stops at the gate, and what the audit log calls it."""

    status: int
    body: dict[str, Any]
    outcome: str


def home_of(config: Any) -> str:
    """Return the usable core.ui.home of *config*; a malformed one reads as not set."""
    value = config.get(HOME_KEY, "")
    return "" if home_problem(value) else str(value or "").strip()


def landing(ipc: IpcServer) -> str:
    """Return where '/' leads: the console on its own port, else core.ui.home ('' for nowhere)."""
    if current_door() == CONSOLE_DOOR and ipc.lookup_static(UI_PREFIX) is not None:
        return f"{UI_PREFIX}/"
    return ipc.home


def _own_job(path: str, target: str, method: str) -> bool:
    """Return True for one job by its id (its owner's to read) or a cancel, not for the list."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(target).query)
    return path == JOBS_PATH and (method == "POST" or bool(query.get("id", [""])[0].strip()))


def _belongs_to_console(ipc: IpcServer, path: str, target: str, method: str) -> bool:
    """Return True when what answers *path* is the console's, as this request's port sees it."""
    split = current_door() == APPLICATION_DOOR
    if path in CONSOLE_ROUTES:
        return (split or path not in _ACTS) and not _own_job(path, target, method)
    route = ipc.lookup_route(path)
    if route is not None:
        return route.console
    mounted = ipc.lookup_static(path)
    if mounted is None or not mounted[0].console:
        return False
    # the console's own page holds the sign-in and no secret: only the port hides it
    return split or mounted[0].route_prefix != UI_PREFIX


def visible_contract(contract: dict[str, Any]) -> dict[str, Any]:
    """Return *contract* (GET /api/v1/schema) without the console when its port is another one."""
    if current_door() != APPLICATION_DOOR:
        return contract
    kept = {
        key: [item for item in contract[key] if not item.get("console")]
        for key in ("static_mounts", "module_routes")
    }
    routes = [item for item in contract["routes"] if item["path"] not in CONSOLE_ROUTES]
    return {**contract, **kept, "routes": routes}


def _limited(path: str, caller: Caller) -> Refusal:
    return Refusal(
        403,
        {
            "error": f"the token of {caller.name} does not open {path}",
            "hint": "it is limited to the paths 'kdx users list' shows",
        },
        "denied: limited token",
    )


def refused(ipc: IpcServer, target: str, method: str, caller: Caller | None) -> Refusal | None:
    """Return the answer that stops this request here, or None to let the route decide."""
    path = normalize_route_path(target)
    if caller is not None and not opens(caller.paths, target):
        return _limited(path, caller)
    role = ipc.console_role
    if not _belongs_to_console(ipc, path, target, method) or reads_console(caller, role):
        return None
    if may_read(caller, path, method):
        return None
    if current_door() == APPLICATION_DOOR:
        missing = {"error": f"no such endpoint: {path}"}
        return Refusal(404, missing, "denied: the console has a port of its own")
    if caller is None:
        body = {"error": f"{path} needs a signed-in caller with the {role} role"}
        return Refusal(401, body, "unauthenticated")
    body = {
        "error": f"{path} belongs to the console, which needs the {role} role; "
        f"{caller.name} is {caller.role}",
        "hint": "an admin sets who may read it with core.ui.console_role, or gives one right to "
        "read with 'kdx users grant'",
        "console_role": role,
        "home": ipc.home,
    }
    return Refusal(403, body, f"denied: the console needs {role}")
