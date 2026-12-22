"""The end of every command: the JSON answer is complete, and a reader may have left.

'kdx logs | head -1' closes the pipe early, and that is no error.
"""

from __future__ import annotations

import functools
import os
import sys
from collections.abc import Callable, Sequence
from typing import Final

from .json_answer import ANSWER

PIPE_CLOSED: Final[int] = 141
"""128 + SIGPIPE, what a shell reports for any program whose reader left."""

Main = Callable[..., int]


def console_command(main: Main) -> Main:
    """Wrap *main*: --json always leaves an answer, a closed stdout is no traceback."""

    @functools.wraps(main)
    def run(argv: Sequence[str] | None = None) -> int:
        ANSWER.begin(False)
        try:
            code = main(argv)
            if (owed := ANSWER.missing(code)) is not None:
                print(owed)
            sys.stdout.flush()  # here, not at the interpreter's exit, where it cannot be caught
            return code
        except BrokenPipeError:
            _point_at_nothing()
            return PIPE_CLOSED

    return run


def _point_at_nothing() -> None:
    """Send what is still buffered to the null device, so the exit's own flush succeeds."""
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, sys.stdout.fileno())
        os.close(null)
    except (OSError, ValueError):  # stdout is no real file (a test's capture)
        return
