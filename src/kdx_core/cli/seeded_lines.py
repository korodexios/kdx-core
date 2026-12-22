"""Lines of a seeded module that hold a name or a title: they fit, however long that is."""

from __future__ import annotations

import json
import textwrap
from typing import Final

LINE_LENGTH: Final[int] = 100
"""The line length of a seeded project's ruff configuration."""


def docstring(indent: str, text: str, name: str) -> str:
    """Return *text* as a docstring line; when that is too long, one that only says the name."""
    line = f'{indent}"""{text}"""\n'
    return line if len(line) <= LINE_LENGTH + 1 else f'{indent}"""The {name} module."""\n'


def described(description: str) -> str:
    """Return the line of the class that sets its description, wrapped as 'ruff format' does."""
    literal = json.dumps(description, ensure_ascii=False)
    if len(literal) <= LINE_LENGTH - len("    description = "):
        return f"    description = {literal}\n"
    room = LINE_LENGTH - len('        ""')
    parts = [description]
    if len(literal) > room + 2:
        parts = textwrap.wrap(description, room // 2 * 2 - 10, drop_whitespace=False)
    lines = "".join(f"        {json.dumps(part, ensure_ascii=False)}\n" for part in parts)
    return f"    description = (\n{lines}    )\n"


def wired(name: str) -> str:
    """Return what the help of 'ping' says about *name*."""
    return "is wired into the chassis" if len(name) <= 32 else "answers"


__all__ = ["LINE_LENGTH", "described", "docstring", "wired"]
