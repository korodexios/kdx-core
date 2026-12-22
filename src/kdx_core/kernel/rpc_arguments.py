"""The arguments of a delegated command: tokens, a mapping, or some of each."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .cli_contract import CliArgument, add_command_arguments


def fill_parser(parser: Any, arguments: Sequence[CliArgument], given: Mapping[str, Any]) -> None:
    """Attach *arguments* for a delegated call whose mapping already brings the *given* ones.

    A page sends a secret in the body and the rest as tokens: both together are the call, so
    the tokens are not asked for what the body holds. ``null`` and an empty list hold nothing.
    """
    add_command_arguments(parser, arguments)
    names = {str(name) for name, value in given.items() if value is not None and value != []}
    for action in parser._actions:
        if action.dest in names:
            action.required = False


__all__ = ["fill_parser"]
