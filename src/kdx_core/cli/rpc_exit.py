"""What a client of the daemon reports: the command's exit code, or that no daemon answers."""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ..constants import TAG_ERROR, TAG_OK, ExitCode
from .render import dump_json, print_key_values, write_line, write_status


def rpc_exit_code(status: int, payload: Mapping[str, Any]) -> int:
    """Return the exit code for an RPC reply.

    A refused or failed request (HTTP 400 and up) is 1. An answered one carries the
    handler's own code in ``result.exit_code`` (0, 1, or a module's verdict such as 4),
    so a script gets the same code from ``kdx --remote cmd`` as from ``kdx cmd``.
    """
    if status >= 400:
        return int(ExitCode.ERROR)
    result = payload.get("result")
    code = result.get("exit_code") if isinstance(result, Mapping) else None
    return code if isinstance(code, int) and not isinstance(code, bool) else int(ExitCode.SUCCESS)


def json_no_daemon(discovery_file: Path | str) -> int:
    """Print the machine answer for "no daemon" and return exit code 1.

    The payload and the stderr note stay English and untranslated: scripts read them.
    """
    dump_json(
        {"ok": False, "error": "no daemon is answering", "discovery_file": str(discovery_file)}
    )
    print("[i] no daemon is answering; start one with 'kdx run'", file=sys.stderr)
    return int(ExitCode.ERROR)


def render_rpc_reply(payload: Mapping[str, Any], command: str, *, as_json: bool) -> None:
    """Print a daemon RPC reply the same way whether 'kdx rpc' or '--remote' sent it."""
    if as_json:
        dump_json(payload)
        return
    ok = bool(payload.get("ok"))
    result = payload.get("result")
    if ok and isinstance(result, dict):
        output = str(result.get("output") or "")
        if output:
            write_line(output.rstrip("\n"), raw=True)
        print_key_values(
            [
                ("command", str(result.get("path") or command)),
                ("exit code", str(result.get("exit_code", 0))),
                ("module", str(result.get("module", "-"))),
            ]
        )
        health = result.get("health")
        if isinstance(health, dict):
            print_key_values(
                [
                    ("state", str(health.get("state", "-"))),
                    ("version", str(health.get("version", "-"))),
                    ("error", str(health.get("error") or "(none)")),
                ]
            )
    elif not ok:
        write_status(str(payload.get("error") or "the daemon rejected the call"), tag=TAG_ERROR)
    else:
        write_status(f"{command}: {result}", tag=TAG_OK)


def render_remote_reply(
    status: int, payload: Mapping[str, Any], command: str, argv: Sequence[str]
) -> int:
    """Print what 'kdx --remote' shows and return its exit code.

    With ``--json`` in *argv* that is the command's own output and nothing else.

    A script parses that stdout, so the footer is dropped and an error goes to stderr. A
    ``--json`` after ``--`` is data for the command and does not count.
    """
    own = list(argv)
    if "--json" not in (own[: own.index("--")] if "--" in own else own):
        render_rpc_reply(payload, command, as_json=False)
        return rpc_exit_code(status, payload)
    result = payload.get("result")
    if isinstance(result, Mapping):
        output = str(result.get("output") or "").rstrip("\n")
        if output:
            write_line(output, raw=True)
    elif payload.get("ok"):
        dump_json(result)
    if not payload.get("ok"):
        error = str(payload.get("error") or "the daemon rejected the call")
        print(f"{TAG_ERROR} {error}", file=sys.stderr)
    return rpc_exit_code(status, payload)
