"""Colours a page writes by hand, where a theme cannot reach them.

``kdx ui theme check --page web/src`` lists every colour outside the page's own ``:root``
fallback, so a person sees what stays the same when the theme changes. It is advice, not a rule:
a chart or a logo may well keep its colours.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .ui_theme import ThemeError

PAGE_SUFFIXES = frozenset(
    {".css", ".scss", ".html", ".vue", ".svelte", ".js", ".jsx", ".ts", ".tsx"}
)
SKIPPED = frozenset({"node_modules", "dist", "build", ".git", "coverage", "test-results"})
MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_FILES = 5000

_COMMENT = re.compile(r"/\*.*?\*/|<!--.*?-->|(?<![:\w])//[^\n]*", re.S)
_ROOT = re.compile(r":root\b[^{};]*\{[^{}]*\}")
_FALLBACK = re.compile(r"var\(\s*--[\w-]+\s*,[^()]*(?:\([^()]*\)[^()]*)*\)")
_NAMED = "white|black|red|green|blue|yellow|orange|purple|pink|brown|gray|grey|silver|navy|teal"
_COLOR = re.compile(
    r"(?<=[\s:=,(\"'`])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b(?!\s*[{\w-])"
    r"|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\([^()]*\)"
    rf"|(?<=:)\s*(?:{_NAMED})\b(?=\s*(?:[;}}!]|$))",
    re.M,
)
_LINK = re.compile(r"""(?:href|url|to|id|for)\s*[=(]\s*["'`]?$""")


@dataclass(frozen=True, slots=True)
class PageColor:
    """One hand-written colour: which file and line, and the colour as written."""

    file: str
    line: int
    color: str

    def as_dict(self) -> dict[str, Any]:
        return {"file": self.file, "line": self.line, "color": self.color}


def _blank(text: str, pattern: re.Pattern[str]) -> str:
    """Return *text* with every match of *pattern* turned to spaces, its lines kept."""
    return pattern.sub(lambda found: re.sub(r"[^\n]", " ", found[0]), text)


def colors_in(text: str, name: str = "") -> list[PageColor]:
    """Return the colours *text* writes outside comments, ``:root`` rules and ``var(--x, ...)``."""
    for pattern in (_COMMENT, _ROOT, _FALLBACK):
        text = _blank(text, pattern)
    found: list[PageColor] = []
    for match in _COLOR.finditer(text):
        if _LINK.search(text, max(0, match.start() - 12), match.start()):
            continue  # href="#add" is an address, not a colour
        line = text.count("\n", 0, match.start() + len(match[0]) - len(match[0].lstrip())) + 1
        found.append(PageColor(name, line, " ".join(match[0].split())))
    return found


def _files(target: Path) -> Iterator[Path]:
    if target.is_file():
        yield target
        return
    seen = 0
    for path in sorted(target.rglob("*")):
        inside = path.relative_to(target)
        if path.suffix not in PAGE_SUFFIXES or SKIPPED & set(inside.parts) or not path.is_file():
            continue
        seen += 1
        if seen > MAX_FILES:
            raise ThemeError(f"{target}: more than {MAX_FILES} files; name a smaller folder")
        yield path


def page_colors(target: Path) -> list[PageColor]:
    """Return the hand-written colours of a page's file or folder; ThemeError when unreadable."""
    if not target.exists():
        raise ThemeError(f"{target}: no such file or folder")
    found: list[PageColor] = []
    for path in _files(target):
        name = path.name if target.is_file() else path.relative_to(target).as_posix()
        try:
            if path.stat().st_size > MAX_PAGE_BYTES:
                continue
            found += colors_in(path.read_text(encoding="utf-8", errors="replace"), name)
        except OSError as exc:
            raise ThemeError(f"{path}: {exc.strerror or exc}") from exc
    return found
