"""Which folders `kdx backup plan|run` may name when the call comes over the control plane.

A terminal user reads and writes their own files, so a local call is not limited. A call from
the control plane (rpc, MCP, WebSocket) runs as the daemon: an operator naming `--source ~/.ssh`
would read the file names and sizes of a folder they cannot see, and `--dest` would aim the
daemon's writes anywhere. Unless the caller is a full admin, `--source` must stay inside the
project root or the configured source, and `--dest` inside the configured destination: a copy of
`var/` in a folder the project serves would hand out the daemon's own token, and one in
`modules/` would run. A relative path is read against the root.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def own_folders(config: Any, paths: Any) -> tuple[Path, Path]:
    """Return the configured source and destination: a relative one is the project's.

    Read against the project root wherever the command runs, or 'kdx --home P backup run' typed
    in another folder would copy that folder's ``data`` without a word.
    """
    root = Path(paths.root)
    source = config.get_str("source", str(root))
    dest = config.get_str("dest", str(paths.data_dir / "backups"))
    return root / Path(source).expanduser(), root / Path(dest).expanduser()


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
    home = (configured if configured.is_absolute() else root / configured).resolve()
    allowed = (home,) if option == "dest" else (root, home)
    if not any(_inside(resolved, folder) for folder in allowed):
        raise PermissionError(
            f"--{option} {value} is not allowed over the control plane: {caller.name} "
            f"({caller.role}) may name only folders inside {' or '.join(map(str, allowed))} "
            "(an admin without a limit may name any)"
        )
    return str(resolved)
