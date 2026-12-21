"""Which folders `kdx backup plan|run` may name when the call comes over the control plane.

A terminal user reads and writes their own files, so a local call is not limited. A call from
the control plane (rpc, MCP, WebSocket) runs as the daemon: an operator naming `--source ~/.ssh`
would read the file names and sizes of a folder they cannot see, and `--dest` would aim the
daemon's writes anywhere. Unless the caller is an admin, both must stay inside the project root
or the folders the configuration already names; a relative path is read against the root.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def confined(request: Any, option: str, configured: Path) -> str | None:
    """Return the *option* value for this caller; raise PermissionError when it is not allowed."""
    value = request.option(option)
    caller = request.caller
    if not value or caller is None or caller.full_admin:
        return str(value) if value else None
    root = Path(request.context.paths.root).resolve()
    given = Path(str(value)).expanduser()
    resolved = (given if given.is_absolute() else root / given).resolve()
    configured = Path(configured)
    allowed = (root, (configured if configured.is_absolute() else root / configured).resolve())
    if not any(_inside(resolved, folder) for folder in allowed):
        raise PermissionError(
            f"--{option} {value} is outside the project; over the control plane "
            f"{caller.name} ({caller.role}) may name only folders inside {root} or the "
            f"configured {option} (an admin may name any)"
        )
    return str(resolved)
