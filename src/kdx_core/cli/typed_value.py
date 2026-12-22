"""A value for a command: given, read from a pipe, or asked for without showing it."""

from __future__ import annotations

import sys
from typing import Any

from ..config.editor import ConfigEditError
from ..kernel.cli_contract import CliArgument, CliRequest
from ..kernel.prompts import ask_hidden

VALUE_ARGS = (
    CliArgument(
        ("value",),
        metavar="VALUE",
        nargs="?",
        help="The new value. Without it kdx asks and shows nothing, so a secret "
        "stays out of the shell history and the process list.",
    ),
    CliArgument(
        ("--stdin",),
        dest="from_stdin",
        action="store_true",
        help="Read the value from standard input (one line).",
    ),
)
"""How 'kdx config set' takes its value."""


def typed_value(request: CliRequest, name: str, given: Any, *, ask: bool = False) -> str:
    """Return the value of *name*: as *given*, from a pipe (--stdin), or asked for unseen.

    With *ask* a given value is ignored ('--phrase -'). A call over the control plane has no
    terminal and no pipe of its own, so there the value must be given.
    """
    piped = request.flag("from_stdin") or (ask and not sys.stdin.isatty())
    if given is not None and not ask:
        if piped:
            raise ConfigEditError(f"{name}: give the value or --stdin", hint="not both")
        return str(given)
    if request.caller is not None or not (piped or sys.stdin.isatty()):
        raise ConfigEditError(
            f"{name} needs a value", hint="'--stdin' reads it from a pipe: ... | kdx config set KEY"
        )
    value = sys.stdin.readline().rstrip("\r\n") if piped else ask_hidden(f"{name}: ")
    if not value:
        raise ConfigEditError(f"{name} is empty", hint="'kdx config unset KEY' removes a key")
    return value


__all__ = ["VALUE_ARGS", "typed_value"]
