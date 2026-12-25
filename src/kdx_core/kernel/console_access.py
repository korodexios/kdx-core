"""Who may see the console: one answer for routes, commands, agent tools and events.

The console (``/ui/``) is the admins' side of a project, its own page (``/app/``) the side of
the people who use it. ``core.ui.console_role`` names the least role that may read the console
(default ``viewer``: everyone signed in), and ``core.ui.port`` can give it a port of its own.
Both ask the same question of a request - :func:`reads_console` - and everything that would tell
the chassis' state asks it on the server:

- a route of a chassis module that is not in :data:`APPLICATION_ROUTES` (metrics, logs, the
  configuration ...), the status and the jobs, and any route or mount declared ``console=True``;
- a command of a chassis module over rpc, the WebSocket or MCP (``kdx metrics``, ``kdx backup``);
- the core MCP tools (``kdx_health``, ``kdx_logs``, ``kdx_config``, ``kdx_metrics``);
- the event feeds, which then carry only what the project's own modules publish.

What belongs to the project stays open under its own roles, and so does what any page needs:
signing in and out, ``whoami``, the password, the person's preferences, the theme.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Final

from ..config.ui_fields import CONSOLE_ROLE_KEY
from ..constants import MODULE_PACKAGE
from .ipc_wire import MAX_STREAMS
from .read_grants import ROUTES_OF
from .users import ROLES, Caller, control_plane_request, current_caller, role_allows

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..events.bus import Event
    from .cli_contract import CliCommand
    from .jobs import Job

OPEN_ROLE: Final[str] = ROLES[0]
CLOSED_ROLE: Final[str] = ROLES[-1]

APPLICATION_ROUTES: Final[frozenset[str]] = frozenset(
    {
        # signing in and out, one's own password and preferences
        "/api/v1/ui/login",
        "/api/v1/ui/login-code",
        "/api/v1/ui/password",
        "/api/v1/ui/password-login",
        "/api/v1/ui/prefs",
        "/api/v1/ui/session",
        "/api/v1/ui/setup",
        "/api/v1/ui/sign-in",
        "/api/v1/ui/token-policy",
        # what any page looks and reads like
        "/api/v1/ui/i18n",
        "/api/v1/ui/theme",
        "/api/v1/ui/theme.css",
        "/api/v1/ui/ui.css",
        "/api/v1/ui/client.js",
        "/api/v1/ui/markdown.js",
        # open, but carrying only what the caller may see
        "/api/v1/mcp",
        "/api/v1/ui/events",
        "/api/v1/ws",
        # any page counts its events and may let an operator write to the author
        "/api/v1/insights/message",
        "/api/v1/insights/page",
        # other systems post here
        "/api/v1/insights-in",
        "/api/v1/webhooks/inbound",
    }
)
"""The routes of chassis modules an application may use; every other one is the console's.

The list is what is open, so a new route of a chassis module stays in the console until someone
decides otherwise (tests/test_console_role.py holds the full table).
"""

EVERY_DOOR: Final[str] = ""
"""The one port of a daemon without core.ui.port: it serves the console and the application."""
CONSOLE_DOOR: Final[str] = "console"
APPLICATION_DOOR: Final[str] = "application"
_DOOR: ContextVar[str] = ContextVar("kdx_door", default=EVERY_DOOR)


def console_role(config: Any) -> str:
    """Return core.ui.console_role; a value that is no role closes the console to all but admins."""
    written = str(config.get(CONSOLE_ROLE_KEY, OPEN_ROLE) or OPEN_ROLE).strip().lower()
    return written if written in ROLES else CLOSED_ROLE


@contextlib.contextmanager
def through_door(door: str) -> Iterator[None]:
    """Mark the block as serving a request that came in by *door*."""
    token = _DOOR.set(door)
    try:
        yield
    finally:
        _DOOR.reset(token)


def current_door() -> str:
    """Return the door of the request this thread serves; EVERY_DOOR in a terminal."""
    return _DOOR.get()


def reads_console(caller: Caller | None, role: str, door: str | None = None) -> bool:
    """Return True when *caller* may see the console, asked for by *door* [this request's].

    The application's port never shows it, to an admin either. A terminal on the daemon's
    machine (no control-plane request) always may; an anonymous request only while the console
    is open to every role.
    """
    if (current_door() if door is None else door) == APPLICATION_DOOR:
        return False
    if caller is None:
        return control_plane_request() is None or role == OPEN_ROLE
    return role_allows(caller.holder or caller.role, role)


def rights_here(caller: Caller | None) -> tuple[str, ...]:
    """Return what *caller* may read beside the role, by the door of this request."""
    return caller.grants if caller is not None and current_door() != APPLICATION_DOOR else ()


def may_read(caller: Caller | None, path: str, method: str = "GET") -> bool:
    """Return True when a right of *caller* opens the console's *path* (read_grants.py)."""
    reads = method.upper() in ("GET", "HEAD")
    return reads and any(path in ROUTES_OF[right] for right in rights_here(caller))


def may_know_job(job: Job, config: Any) -> bool:
    """Return True when this request may learn that *job* exists."""
    caller = current_caller()
    return caller is None or job.owned_by(caller) or reads_console(caller, console_role(config))


def stream_slots() -> int:
    """Return how many open feeds this request may bring the daemon to.

    An eighth of MAX_STREAMS stays for admins, so nobody else's feeds can keep them out.
    """
    caller = current_caller()
    admin = caller is not None and caller.full_admin
    spare = 0 if admin or control_plane_request() is None else MAX_STREAMS // 8
    return MAX_STREAMS - spare


def _of_the_project(module: Any) -> bool:
    """Return True when the project brought *module*, False when the chassis ships it."""
    home = type(module).__module__
    return home != MODULE_PACKAGE and not home.startswith(MODULE_PACKAGE + ".")


def console_owns(module: Any, path: str) -> bool:
    """Return True when the route *path* of *module* belongs to the console."""
    return not _of_the_project(module) and path not in APPLICATION_ROUTES


def project_modules(registry: Any) -> list[Any]:
    """Return the records of the modules the project brought."""
    records = registry.ordered() if registry is not None else []
    return [record for record in records if _of_the_project(record.module)]


def project_commands(registry: Any) -> list[CliCommand]:
    """Return the commands the project's own modules contribute, whatever they call themselves."""
    return [command for record in project_modules(registry) for command in record.commands]


def command_refusal(chassis: Any, top: CliCommand, command: str) -> str:
    """Return why this request may not run *command*, below the group *top*; '' when it may."""
    caller, role = current_caller(), console_role(chassis.config)
    if reads_console(caller, role) or any(
        item is top for item in project_commands(chassis.registry)
    ):
        return ""
    if current_door() == APPLICATION_DOOR:
        return f"'kdx {command}' belongs to the console, which has a port of its own (core.ui.port)"
    who = f"{caller.name} is {caller.holder or caller.role}" if caller else "nobody is signed in"
    return f"'kdx {command}' belongs to the console, which needs the {role} role; {who}"


def application_event(registry: Any, event: Event) -> bool:
    """Return True when a module of the project published *event*, so its page may hear it.

    An allow-list: the event names a project module as its source or, without a source, as its
    first word. Everything of the chassis and its modules (sign-ins, jobs, tasks, inbound
    events) stays in the console, and so does a name that belongs to the chassis.
    """
    first = str(event.name).split(".", 1)[0]
    if first in ("core", "module", "ui"):
        return False
    record = registry.get(str(event.source or first)) if registry is not None else None
    return record is not None and _of_the_project(record.module)
