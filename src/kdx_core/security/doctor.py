"""What 'kdx doctor' says about security: plain sentences with one command each, no traces.

The chassis adds these to its own checks: an unknown ``core.security.level``, user tokens
that sleep or are about to, and the old tokens a rotation keeps alive.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from ..kernel.caller_check import DAY, asleep
from ..kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity, diagnostic_check
from .console_doctor import console_checks
from .host_state import git_checks
from .keystore import KeyStoreError, locate, project_key_name
from .level import DEFAULT_LEVEL, LEVEL_KEY, LEVELS, configured_level, policy_for

WARN_DAYS = 14
"""Days ahead 'kdx doctor' warns that an unused token will be switched off."""


def _check(name: str, message: str, hint: str, severity: DiagnosticSeverity) -> DiagnosticCheck:
    return diagnostic_check(
        name=name, message=message, severity=severity, hint=hint, module="security"
    )


def level_checks(config: Any) -> list[DiagnosticCheck]:
    """Warn when the written level is not one; a valid level needs no line."""
    written = configured_level(config)
    if written in LEVELS:
        return []
    return [
        _check(
            "security-level",
            f"{LEVEL_KEY} {written!r} is not a level; {DEFAULT_LEVEL} applies",
            f"kdx config set {LEVEL_KEY} standard",
            DiagnosticSeverity.WARNING,
        )
    ]


def token_checks(config: Any, users: Any, now: float | None = None) -> list[DiagnosticCheck]:
    """Name the sleeping tokens and the ones that fall asleep within WARN_DAYS."""
    days = policy_for(config).token_sleep_days
    if users is None:
        return []
    moment = time.time() if now is None else now
    checks: list[DiagnosticCheck] = []
    for user in users.users():
        if user.old_until > moment:
            checks.append(
                _check(
                    "token-rotation",
                    f"the old token of {user.name} still works until "
                    f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(user.old_until))}",
                    f"switch its clients to the new token, or end it: kdx users rotate {user.name} "
                    "--now",
                    DiagnosticSeverity.INFO,
                )
            )
        if asleep(users, user, days, moment):
            checks.append(
                _check(
                    "token-asleep",
                    f"the token of {user.name} is switched off: unused for more than {days} days",
                    f"kdx users enable {user.name}",
                    DiagnosticSeverity.WARNING,
                )
            )
            continue
        if days <= 0:
            continue  # basic: tokens never sleep
        left = (
            days
            - (moment - max(user.created_at, user.enabled_at, users.usage.last(user.name))) / DAY
        )
        if left <= WARN_DAYS:
            checks.append(
                _check(
                    "token-asleep",
                    f"the token of {user.name} switches off in {max(0, int(left))} "
                    "day(s) unless it is used",
                    f"use it, or later: kdx users enable {user.name}",
                    DiagnosticSeverity.WARNING,
                )
            )
    return checks


def shared_token_checks(config: Any) -> list[DiagnosticCheck]:
    """Warn about a static core.ipc.token: one admin password for everyone, never named."""
    if not str(config.get_str("core.ipc.token", "") or "").strip():
        return []
    return [
        _check(
            "shared-token",
            "core.ipc.token is a static admin token: whoever holds it is admin, "
            "it never expires and the audit log names nobody but 'owner'",
            "give each person and tool a named user (kdx users add NAME --role operator), then "
            "remove core.ipc.token",
            DiagnosticSeverity.WARNING,
        )
    ]


def security_summary(config: Any, root: str | Path) -> str:
    """Return the one status line: the level and where the master key lives."""
    try:
        found = locate(project_key_name(root))
        where = f"{found.store} ({found.path})" if found else "not made yet"
    except KeyStoreError as exc:
        where = f"unreadable: {exc.message}"
    return f"level {policy_for(config).level}, master key {where}"


def vault_checks(config: Any, local_file: Path) -> list[DiagnosticCheck]:
    """Say when the vault does not open, and when secrets sit in clear text at a sealing level."""
    from .sealing import clear_secrets
    from .vault import sealed_layer

    checks: list[DiagnosticCheck] = []
    problem = sealed_layer({}, local_file)[1]
    if problem:
        checks.append(
            _check(
                "secret-vault",
                f"kdx.local.vault does not open: {problem}",
                "on a new machine follow docs/SECURITY.md 'Moving to another machine'",
                DiagnosticSeverity.ERROR,
            )
        )
    clear = sorted(clear_secrets(local_file)) if policy_for(config).seal_secrets else []
    if clear:
        checks.append(
            _check(
                "secret-vault",
                f"{local_file.name} holds {len(clear)} secret(s) in clear text: {', '.join(clear)}",
                "seal them with one command: kdx secrets seal",
                DiagnosticSeverity.WARNING,
            )
        )
    return checks


def backup_key_checks(config: Any, root: Path) -> list[DiagnosticCheck]:
    """Ask for the backup recovery phrase to be written down until it was shown once."""
    from .backup_key import phrase_unseen

    if not phrase_unseen(config, root):
        return []
    return [
        _check(
            "backup-key",
            "backups are encrypted and their key lives only on this machine",
            "show the recovery phrase and write it down: kdx backup key",
            DiagnosticSeverity.WARNING,
        )
    ]


def security_checks(chassis: Any) -> list[DiagnosticCheck]:
    """Return every security finding for the chassis' doctor report."""
    config = chassis.config
    local = Path(config.local_config_file or Path(chassis.paths.root) / "kdx.local.yml")
    return [
        *level_checks(config),
        *shared_token_checks(config),
        *console_checks(config, chassis.users),
        *token_checks(config, chassis.users),
        *vault_checks(config, local),
        *backup_key_checks(config, Path(chassis.paths.root)),
        *git_checks(Path(chassis.paths.root), Path(chassis.paths.durable_dir)),
    ]
