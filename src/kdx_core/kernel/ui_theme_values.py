"""What a theme token may hold: a colour, or a shape inside the range that keeps a page usable."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

SHAPES: Final[tuple[str, ...]] = (
    "radius",
    "font",
    "font-size",
    "btn-radius",
    "btn-weight",
    "btn-border",
    "shadow",
)
_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_VEIL = re.compile(r"^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_LENGTH = re.compile(r"^(\d{1,3}(?:\.\d{1,3})?)(px|rem)$|^0$")
MAX_RADIUS = {"px": 48.0, "rem": 3.0}
MAX_BUTTON_RADIUS = {"px": 999.0, "rem": 3.0}  # 999px: a button with round ends
_FONT_NAME = r"(?:\"[A-Za-z0-9][A-Za-z0-9 _-]{0,39}\"|-?[A-Za-z][A-Za-z0-9-]{0,39})"
_FONT = re.compile(rf"^{_FONT_NAME}(?:\s*,\s*{_FONT_NAME}){{0,9}}$")
DEFAULT_FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'
_PIXELS = {"font-size": (12.0, 20.0), "btn-border": (0.0, 3.0)}
"""Tokens given in pixels, with the least and the largest value that keeps a page usable."""


def value_problem(name: str, text: str) -> str:
    """Return what the value of token *name* must be when *text* is not that, else ''."""
    if name in ("veil", "shadow"):
        return "" if _VEIL.match(text) else "a colour like #000000 or, see-through, #00000099"
    if name in SHAPES:
        return _shape_problem(name, text)
    return "" if _COLOR.match(text) else "a colour like #1e1d25"


def _length_problem(text: str, most: Mapping[str, float]) -> str:
    found = _LENGTH.match(text)
    if found and (not found[1] or float(found[1]) <= most[found[2]]):
        return ""
    return f"a length like 8px or 0.5rem (at most {most['px']:g}px or {most['rem']:g}rem)"


def _shape_problem(name: str, text: str) -> str:
    """The same for the tokens of :data:`SHAPES`, each inside the range that keeps a page usable."""
    if name == "radius":
        return _length_problem(text, MAX_RADIUS)
    if name == "font":
        ok = bool(_FONT.match(text))
        return "" if ok else 'font names, such as "Atkinson Hyperlegible", system-ui, sans-serif'
    if name == "btn-weight":
        return "" if text in ("400", "500", "600", "700") else "400, 500, 600 or 700"
    if name == "btn-radius":
        return _length_problem(text, MAX_BUTTON_RADIUS)
    low, high = _PIXELS[name]
    size = re.match(r"^(\d{1,2}(?:\.\d{1,2})?)px$", "0px" if text == "0" else text)
    if size and low <= float(size[1]) <= high:
        return ""
    return f"a size from {low:g}px to {high:g}px"


def clean_value(name: str, text: str) -> str:
    """Return a checked value the way the stylesheet needs it."""
    if text == "0" and name in SHAPES:
        return "0px"  # calc() takes a length, and a bare 0 is a number there
    return text if name == "font" else text.lower()


def button_corner(radius: str) -> str:
    """Return the corners of a button beside cards of *radius*: a little less round."""
    found = _LENGTH.match(radius)
    return f"{float(found[1]) * 0.75:g}{found[2]}" if found and found[1] else "0px"
