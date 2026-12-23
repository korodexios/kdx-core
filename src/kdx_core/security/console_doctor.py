"""What 'kdx doctor' says about the console: who may read it, and where people land."""

from __future__ import annotations

from typing import Any

from ..config.ui_fields import (
    CONSOLE_HOME_KEY,
    CONSOLE_ROLE_KEY,
    CONSOLE_ROLES,
    FRAME_KEY,
    FRAMES,
    HOME_KEY,
    SIDE_LIST_KEY,
    SIDE_LISTS,
    console_home_problem,
    home_problem,
)
from ..kernel.console_access import OPEN_ROLE, console_role
from ..kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity, diagnostic_check
from ..kernel.ipc_hosts import is_loopback_host


def _warn(name: str, message: str, hint: str) -> DiagnosticCheck:
    return diagnostic_check(
        name=name,
        message=message,
        severity=DiagnosticSeverity.WARNING,
        hint=hint,
        module="security",
    )


def _from_the_network(config: Any) -> bool:
    """Return True when another machine reaches the console: a bind, or a proxy in front."""
    host = config.get_str("core.ipc.host", "127.0.0.1").strip()
    if config.get_int("core.ui.port", 0):
        host = config.get_str("core.ui.host", "").strip() or host
    fronted = config.get("core.ui.public_url", "") or config.get("core.ipc.trusted_proxies", [])
    return bool(fronted) or not is_loopback_host(host)


def console_checks(config: Any, users: Any) -> list[DiagnosticCheck]:
    """Warn when everyone signed in reads the console, and about a setting that means nothing."""
    checks: list[DiagnosticCheck] = []
    written = str(config.get(CONSOLE_ROLE_KEY, "") or OPEN_ROLE).strip().lower()
    if written not in CONSOLE_ROLES:
        checks.append(
            _warn(
                "console-role",
                f"{CONSOLE_ROLE_KEY} {written!r} is not a role; only an admin sees the console",
                f"kdx config set {CONSOLE_ROLE_KEY} admin",
            )
        )
    if problem := home_problem(config.get(HOME_KEY, "")):
        checks.append(_warn("console-home", problem, f"kdx config set {HOME_KEY} /app/"))
    if problem := console_home_problem(config.get(CONSOLE_HOME_KEY, "")):
        checks.append(_warn("console-home", problem, f"kdx config set {CONSOLE_HOME_KEY} ''"))
    for key, words in ((FRAME_KEY, FRAMES), (SIDE_LIST_KEY, SIDE_LISTS)):
        if (word := config.get(key, words[0])) not in words:
            choices = ", ".join(words)
            message = f"{key} {word!r} is none of {choices}; pages use {words[0]!r}"
            checks.append(_warn("console-frame", message, f"kdx config set {key} {words[0]}"))
    people = [
        user.name
        for user in (users.users() if users is not None else [])
        if user.role != CONSOLE_ROLES[-1] and not user.paths
    ]
    if people and console_role(config) == OPEN_ROLE and _from_the_network(config):
        checks.append(
            _warn(
                "console-open",
                f"{len(people)} account(s) below admin may read the whole console (status, logs, "
                f"configuration), and the network reaches it: {', '.join(people[:5])}",
                f"let only admins in: kdx config set {CONSOLE_ROLE_KEY} admin",
            )
        )
    return checks
