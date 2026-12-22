"""Lines of a seeded module that hold a name or a title: they fit, however long that is."""

from __future__ import annotations

import json
import unicodedata
from typing import Final

LINE_LENGTH: Final[int] = 100
"""The line length of a seeded project's ruff configuration."""


def width(text: str) -> int:
    """Return how many columns *text* takes: a Chinese character or an emoji takes two."""
    return sum(
        0 if unicodedata.combining(char) else 1 + (unicodedata.east_asian_width(char) in "WF")
        for char in text
    )


def wrapped(text: str, room: int) -> list[str]:
    """Return *text* in parts whose literals take at most *room* columns, cut after a blank."""
    parts: list[str] = []
    line = ""
    for char in text:
        if line and width(json.dumps(line + char, ensure_ascii=False)) > room:
            cut = line.rfind(" ") + 1 or len(line)
            parts.append(line[:cut])
            line = line[cut:]
        line += char
    return [*parts, line]


def docstring(indent: str, text: str, name: str) -> str:
    """Return *text* as a docstring line; when that is too long, one that only says the name."""
    line = f'{indent}"""{text}"""\n'
    return line if width(line) <= LINE_LENGTH + 1 else f'{indent}"""The {name} module."""\n'


def described(description: str) -> str:
    """Return the line of the class that sets its description, wrapped as 'ruff format' does."""
    literal = json.dumps(description, ensure_ascii=False)
    if width(literal) <= LINE_LENGTH - len("    description = "):
        return f"    description = {literal}\n"
    parts = wrapped(description, LINE_LENGTH - len("        "))
    lines = "".join(f"        {json.dumps(part, ensure_ascii=False)}\n" for part in parts)
    return f"    description = (\n{lines}    )\n"


def wired(name: str) -> str:
    """Return what the help of 'ping' says about *name*."""
    return "is wired into the chassis" if len(name) <= 32 else "answers"


__all__ = ["LINE_LENGTH", "described", "docstring", "width", "wired", "wrapped"]
