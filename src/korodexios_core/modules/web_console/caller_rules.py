"""Who a ``kdx ui`` command may act for when it arrives over the control plane.

A command sent over rpc, MCP or the WebSocket runs inside the daemon as the caller who sent it.
Two console commands must not take that at face value: ``kdx ui`` answers with the console URL,
which carries the shared admin token, and ``--user NAME`` on the preference commands would let
an operator rewrite an admin's console (a button that runs a ``danger`` command). A local
terminal (no caller) keeps both.
"""

from __future__ import annotations

from ...kernel.cli_contract import CliRequest
from ...kernel.users import OWNER_NAME


def refuse_over_rpc(request: CliRequest) -> None:
    """Refuse 'kdx ui' over rpc, MCP or the WebSocket: it signs in with the daemon's token."""
    if request.options.get("rpc"):
        raise PermissionError(
            "'kdx ui' runs only in a terminal on the daemon's machine: it prints an admin "
            "sign-in link and opens a browser there"
        )


def prefs_user(request: CliRequest) -> str:
    """Return whose preferences a command touches; a remote caller may name only themself."""
    named = request.option("user")
    caller = request.caller
    if not named:
        # a terminal on the daemon's machine holds the shared token: the owner, as in the browser
        return caller.name if caller is not None else OWNER_NAME
    full_admin = caller is not None and caller.allows("admin") and not caller.paths
    if caller is not None and str(named) != caller.name and not full_admin:
        raise PermissionError(
            f"--user {named} names someone else; {caller.name} ({caller.role}) may "
            "change only their own preferences (an admin may change anyone's)"
        )
    return str(named)
