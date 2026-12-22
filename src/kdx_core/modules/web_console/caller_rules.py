"""Who a ``kdx ui`` command may act for when it arrives over the control plane.

A command sent over rpc, MCP or the WebSocket runs inside the daemon as the caller who sent it.
Two console commands must not take that at face value: ``kdx ui`` answers with the console URL,
which carries the shared admin token, and ``--user NAME`` on the preference commands would let
an operator rewrite an admin's console (a button that runs a ``danger`` command). A local
terminal (no caller) keeps both.
"""

from __future__ import annotations

from pathlib import Path

from ...kernel.cli_contract import CliRequest
from ...kernel.users import OWNER_NAME


def refuse_over_rpc(request: CliRequest) -> None:
    """Refuse 'kdx ui' over rpc, MCP or the WebSocket: it signs in with the daemon's token."""
    if request.options.get("rpc"):
        raise PermissionError(
            "'kdx ui' runs only in a terminal on the daemon's machine: it prints an admin "
            "sign-in link and opens a browser there"
        )


def project_file(request: CliRequest, path: Path) -> Path:
    """Return *path* for a command that reads it; a remote caller names only project files.

    Which files exist on the machine, and what var/ and data/ hold, is an admin's to know.
    """
    caller = request.caller
    if caller is None or caller.full_admin:
        return path
    paths = request.context.paths
    root = Path(paths.root).resolve()
    given = (root / path.expanduser()).resolve()
    closed = [Path(folder).resolve() for folder in (paths.state_dir, paths.durable_dir)]
    if not given.is_relative_to(root) or any(given.is_relative_to(folder) for folder in closed):
        raise PermissionError(
            f"{path} is not allowed over the control plane: {caller.name} ({caller.role}) may "
            "name only files of the project (an admin without a limit may name any)"
        )
    return given


def prefs_user(request: CliRequest) -> str:
    """Return whose preferences a command touches; a remote caller may name only themself."""
    named = request.option("user")
    caller = request.caller
    if not named:
        # a terminal on the daemon's machine holds the shared token: the owner, as in the browser
        return caller.name if caller is not None else OWNER_NAME
    if caller is not None and str(named) != caller.name and not caller.full_admin:
        raise PermissionError(
            f"--user {named} names someone else; {caller.name} ({caller.role}) may "
            "change only their own preferences (an admin may change anyone's)"
        )
    return str(named)
