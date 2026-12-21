"""The control plane's own paths, apart from the types so every kernel file may name them."""

from __future__ import annotations

from typing import Final

HEALTH_PATH = "/health"
STATUS_PATH = "/api/v1/status"
SHUTDOWN_PATH = "/api/v1/shutdown"
SCHEMA_PATH = "/api/v1/schema"
RPC_PATH = "/api/v1/rpc"
RELOAD_PATH = "/api/v1/reload"
JOBS_PATH = "/api/v1/jobs"
WHOAMI_PATH = "/api/v1/whoami"
ROUTES = (
    HEALTH_PATH,
    STATUS_PATH,
    SHUTDOWN_PATH,
    SCHEMA_PATH,
    RPC_PATH,
    RELOAD_PATH,
    JOBS_PATH,
    WHOAMI_PATH,
)
ACTING_ROUTES: Final[frozenset[str]] = frozenset({RPC_PATH, RELOAD_PATH, SHUTDOWN_PATH})
"""Routes that change something; every attempt on them is audited, refused or not."""
CONSOLE_ROUTES: Final[frozenset[str]] = frozenset(
    {STATUS_PATH, JOBS_PATH, RELOAD_PATH, SHUTDOWN_PATH}
)
"""Routes that belong to the console (console_access.py); one's own job by id stays open."""
