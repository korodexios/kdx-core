"""Lines for the log file only: a one-shot command's console shows its answer, not the chassis.

Every ``kdx`` command boots and stops a chassis. Its 'chassis prepared' and 'chassis stopped'
lines belong in the log file, but on the console of 'kdx status' or 'kdx init --help' they
are noise. Such a line goes to the ``<name>.quiet`` child logger; the console handler skips
it unless the log level is DEBUG (``-v``). The daemon logs 'chassis started' and 'chassis
stopped' on its ordinary logger, so the console of 'kdx run' still shows both.
``quiet_console`` goes further for every one-shot command: only warnings and errors.
"""

from __future__ import annotations

import argparse
import logging

QUIET = "quiet"
QUIET_FLAG = "kdx_quiet_console"
"""Attribute set on a console handler that a one-shot command keeps at WARNING."""
"""Name of the child logger whose lines reach the log file but not the console."""


class ConsoleSkipsQuiet(logging.Filter):
    """Console filter: drop ``*.quiet`` records unless the logger runs at DEBUG."""

    def __init__(self, root: logging.Logger) -> None:
        super().__init__()
        self._root = root

    def filter(self, record: logging.LogRecord) -> bool:
        quiet = record.name.endswith(f".{QUIET}")
        return not quiet or self._root.level <= logging.DEBUG


def quiet_one_shot(logger: logging.Logger, namespace: argparse.Namespace) -> None:
    """Keep INFO off the console of a one-shot command; the log file keeps its level.

    A one-shot command answers on stdout; the chassis' INFO chatter (modules stopping, ...)
    is for a daemon's console and the log file. ``-v`` and ``--log-level`` leave the console
    as configured. The chassis ends this quiet when it becomes a daemon (``Chassis.start``),
    wherever that happens: ``kdx run``, a foreground ``kdx ui``, any future serve path.
    """
    if any(getattr(namespace, name, None) for name in ("verbose", "log_level")):
        return
    for handler in logger.handlers:
        if type(handler) is logging.StreamHandler:
            handler.setLevel(max(handler.level, logging.WARNING))
            setattr(handler, QUIET_FLAG, True)


def console_level(handler: logging.Handler, level: int) -> int:
    """Return the level *handler* should run at: *level*, but WARNING while it is quiet."""
    return max(level, logging.WARNING) if getattr(handler, QUIET_FLAG, False) else level


def end_quiet(logger: logging.Logger) -> None:
    """Give the console back its configured level: this process is a daemon now."""
    for handler in logger.handlers:
        if getattr(handler, QUIET_FLAG, False):
            setattr(handler, QUIET_FLAG, False)
            handler.setLevel(logger.level)


__all__ = ["QUIET", "ConsoleSkipsQuiet", "console_level", "end_quiet", "quiet_one_shot"]
