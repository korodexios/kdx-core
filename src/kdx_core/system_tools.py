"""Full paths to the Windows system programs the chassis runs.

Windows looks for a bare program name in the current directory before the system
folders, so ``taskkill`` run from a project folder could start a ``taskkill.exe`` that
somebody left there. The chassis therefore names these programs by their full path.
Stdlib only; computing a path starts nothing.
"""

from __future__ import annotations

import getpass
import os
import subprocess
from pathlib import Path, PureWindowsPath

DEFAULT_SYSTEM_ROOT = r"C:\Windows"


def windows_tool(name: str) -> str:
    """Return the full path of the System32 program *name* (for example taskkill.exe)."""
    root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or DEFAULT_SYSTEM_ROOT
    return str(PureWindowsPath(root, "System32", f"{name}.exe"))


def owner_only_acl(target: Path) -> bool:
    """Cut the inherited entries of *target* and give the current account alone full control.

    Uses the stock 'icacls' tool; returns False when the account or the tool fails.
    """
    try:
        user = getpass.getuser()
    except (OSError, KeyError):
        return False
    try:
        completed = subprocess.run(
            [windows_tool("icacls"), str(target), "/inheritance:r", "/grant:r", f"{user}:F"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0
