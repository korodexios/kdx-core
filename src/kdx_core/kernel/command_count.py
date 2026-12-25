"""Where a delegated command passes on its way: counted, and in debug noted as a step.

The console, a terminal beside the daemon, an agent and a page all run commands through
``Chassis.prepare_rpc``, so this one place sees them all. Without the module 'insights', or while
its level is off, the call is returned as it came.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..exceptions import part_failures
from .audit import mask_command
from .cli_contract import CliCommand
from .context import CoreContext
from .mcp_outcomes import outcomes_on_path

Call = Callable[[], dict[str, Any]]


def counted(
    context: CoreContext,
    call: Call,
    words: Sequence[str],
    top: CliCommand,
    asked: tuple[Mapping[str, Any], threading.Event | None],
) -> Call:
    """Return *call* that also counts how the command *words* below *top* ends and how long it took.

    *asked* holds its arguments, for the debug record, and the event that cancels it.
    """

    def run() -> dict[str, Any]:
        count, note = context.count_event, context.note_step
        if count is None:
            return call()
        args, cancel = asked
        line = mask_command(" ".join([*words, *map(str, args.get("argv") or ())]))
        if note is not None:
            note("command", text=line)
        started, ended = time.monotonic(), "failed"
        try:
            result = call()
            code = int(result.get("exit_code") or 0)
            ended = "done" if code == 0 or code in outcomes_on_path(top, words) else "failed"
            return result
        except part_failures():
            ended = "failed"
            raise
        finally:
            if cancel is not None and cancel.is_set():
                ended = "cancelled"
            seconds = time.monotonic() - started
            count("commands", ".".join(words), seconds, ended, {})
            if note is not None:
                note("command ended", text=line, ended=ended, seconds=round(seconds, 3))

    return run
