"""What the core keeps in ``data/`` for this machine alone, and whether git would publish it.

``data/session.key`` and ``data/owner.key`` sign the console's sessions: with both, anyone can
make a cookie that is the owner. They, the users, the audit log and the queue never belong in a
repository. 'kdx init' writes HOST_STATE into the new project's .gitignore; a project made
before that is told by 'kdx doctor'.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final

from ..kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity

HOST_STATE: Final[tuple[str, ...]] = (
    "data/*.key",
    "data/users.*",
    "data/audit.jsonl*",
    "data/jobs/",
    "data/limiters/",
    "data/db/",
    "data/ui/",
    "data/txn/",
)
"""The .gitignore lines that cover it."""
SECRET_FILES: Final[tuple[str, ...]] = ("session.key", "owner.key", "users.json")
GIT_SECONDS = 5.0


def exposed(root: Path, durable: Path) -> list[str]:
    """Return the secret files git tracks or would add; none without git or a repository."""
    present = [str(durable / name) for name in SECRET_FILES if (durable / name).is_file()]
    if not present:
        return []
    command = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--"]
    try:
        done = subprocess.run(
            [*command, *present], cwd=root, capture_output=True, check=False, timeout=GIT_SECONDS
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if done.returncode != 0:
        return []
    return sorted({name for name in done.stdout.decode(errors="replace").split("\0") if name})


def git_checks(root: Path, durable: Path) -> list[DiagnosticCheck]:
    """Say which of the machine's secrets a commit publishes, and how to take them back."""
    found = exposed(root, durable)
    if not found:
        return []
    return [
        DiagnosticCheck(
            name="secrets-in-git",
            message=f"git commits what signs people in: {', '.join(found)}",
            hint=f"add {', '.join(HOST_STATE)} to .gitignore; if they were ever committed: "
            f"git rm --cached {' '.join(found)}, delete the .key files and restart (everybody "
            "signs in again), and give each user a new token",
            severity=DiagnosticSeverity.ERROR,
            module="core",
        )
    ]


__all__ = ["HOST_STATE", "SECRET_FILES", "exposed", "git_checks"]
