"""Asking a person: while a prompt waits, Ctrl+C ends the command like in any other program.

The chassis records SIGINT and lets its loop stop cleanly. At a prompt no loop is running: the
recorded signal changed nothing, and the next Enter went on with what the person wanted to stop.
"""

from __future__ import annotations

import contextlib
import getpass
import signal
import threading
from collections.abc import Iterator


@contextlib.contextmanager
def interruptible() -> Iterator[None]:
    """Let Ctrl+C raise KeyboardInterrupt inside the block (the main thread's prompts only)."""
    previous = signal.getsignal(signal.SIGINT)
    if threading.current_thread() is not threading.main_thread() or previous is None:
        yield
        return
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


def ask_hidden(prompt: str) -> str:
    """Ask for a password or another secret without echo; Ctrl+D ends the command like Ctrl+C."""
    with interruptible():
        try:
            return getpass.getpass(prompt)
        except EOFError:
            raise KeyboardInterrupt from None


def ask_line(prompt: str) -> str:
    """Ask for one line."""
    with interruptible():
        return input(prompt)
