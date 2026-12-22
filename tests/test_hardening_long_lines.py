"""Hardening phase 14: a child that prints one endless line cannot fill the daemon's memory."""

from __future__ import annotations

import sys
from typing import Any

from kdx_core.kernel.process import MAX_LINE_CHARS, ProcessSupervisor

PY = sys.executable
TEN_MB = 10 * 1024 * 1024
ENDLESS = f"import sys; sys.stdout.write('x' * {TEN_MB}); sys.stdout.write('\\nnext\\n')"


class Lines:
    """A logger stub that keeps what it was given."""

    def __init__(self) -> None:
        self.messages: list[str] = []

    def __getattr__(self, level: str) -> Any:
        return lambda message, **fields: self.messages.append(str(message))


def test_an_endless_line_is_cut_in_the_tail_and_the_log() -> None:
    logger = Lines()
    result = ProcessSupervisor(logger=logger).run([PY, "-c", ENDLESS])
    assert result.ok
    lines = result.stdout.splitlines()
    assert lines[-1] == "next", "the line after the long one is read normally"
    assert len(lines[0]) < MAX_LINE_CHARS + 100 and "characters cut" in lines[0]
    assert max(len(message) for message in logger.messages) < MAX_LINE_CHARS + 100


def test_output_kept_whole_is_not_cut_but_its_log_line_is() -> None:
    logger = Lines()
    result = ProcessSupervisor(logger=logger).run([PY, "-c", ENDLESS], tail_lines=None)
    assert len(result.stdout.splitlines()[0]) == TEN_MB  # parsed whole by its caller
    assert max(len(message) for message in logger.messages) < MAX_LINE_CHARS + 100


def test_a_progress_bar_with_carriage_returns_stays_bounded() -> None:
    script = "import sys\nfor i in range(200000): sys.stdout.write(f'\\r{i:>8}')\nprint()"
    result = ProcessSupervisor().run([PY, "-c", script])
    assert result.ok and len(result.stdout) < MAX_LINE_CHARS + 100
