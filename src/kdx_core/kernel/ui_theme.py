"""Themes: one token set that every console of every project reads.

A theme is a small set of tokens (colours, corners, the font), written as CSS custom properties
(``--kdx-bg``) in a ``.css`` file or as a ``.json`` object, the way an Obsidian snippet restyles
an app. Three
sources, later ones win by name: the built-in themes, ``<project>/themes/`` and the person's
own folder under ``data/ui/themes/``. A file that sets only some tokens inherits the rest
from the built-in ``graphite`` theme; a file with a colour that is not ``#rgb`` / ``#rrggbb``
is refused. A theme may also set the tokens in ``OPTIONAL``. ``check_theme`` measures contrast
(WCAG 2): 4.5:1 for text, 7:1 at level AAA.

``ALIASES`` names the variables projects used before there was a shared set (``--fg``,
``--muted``, ``--acc`` ...), so a page written against them follows the active theme too.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .ui_theme_values import DEFAULT_FONT, SHAPES, button_corner, clean_value, value_problem

TOKENS = (
    "bg",
    "panel",
    "sel",
    "text",
    "muted",
    "line",
    "accent",
    "on-accent",
    "ok",
    "waiting",
    "warning",
    "error",
    "running",
)
OPTIONAL = ("raise", "love", "veil", *SHAPES)
"""Tokens a theme may leave out; :func:`complete` then derives them from its other colours.

``raise``: a surface above a panel (a menu, a dialog). ``love``: the heart of a favourite.
``veil``: what dims the page behind a dialog, the one colour that may be see-through
(``#rrggbbaa``).

:data:`SHAPES` are what else a look is made of. ``radius``: how round a card's corners are
(``8px``, ``0.5rem``); smaller and larger parts follow it. ``font``: font names, a comma list; a
theme never loads a font file. ``font-size``: the size of ordinary text; headings and notes follow
it. ``btn-radius``, ``btn-border``: the corners and the frame of a button. ``btn-weight``: how bold
the main button's text is. ``shadow``: the colour of the shadow under a menu or a dialog,
see-through like ``veil`` (``#0000``: none).
"""
DEFAULT_THEME = "graphite"
DEFAULT_LIGHT = "light"
MAX_THEME_BYTES = 16 * 1024
SUFFIXES = (".css", ".json")
_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
_DECLARATION = re.compile(r"--kdx-([a-z][a-z-]*)\s*:\s*([^;}]+?)\s*(?:;|(?=\}))")

BUILTIN: dict[str, dict[str, str]] = {
    "graphite": {
        "bg": "#17161c",
        "panel": "#1e1d25",
        "sel": "#2a2736",
        "text": "#e6e4ee",
        "muted": "#a8a4ba",
        "line": "#34313f",
        "accent": "#a78bfa",
        "on-accent": "#17161c",
        "ok": "#6ee7a8",
        "waiting": "#f4a261",
        "warning": "#f5c26b",
        "error": "#f28b8b",
        "running": "#6cb6ff",
    },
    "light": {
        "bg": "#f6f5fa",
        "panel": "#ecebf3",
        "sel": "#ddd9ee",
        "text": "#1d1b26",
        "muted": "#5b5870",
        "line": "#cfcce0",
        "accent": "#5b3fd1",
        "on-accent": "#ffffff",
        "ok": "#17794a",
        "waiting": "#a34e0b",
        "warning": "#85560a",
        "error": "#b42323",
        "running": "#1f5fbf",
    },
    "amber": {
        "bg": "#141416",
        "panel": "#1b1b1e",
        "sel": "#2b2a2c",
        "text": "#ececee",
        "muted": "#a0a0a8",
        "line": "#34343a",
        "accent": "#f2a950",
        "on-accent": "#1d1305",
        "ok": "#86d6a0",
        "waiting": "#e5b98a",
        "warning": "#f0cf5a",
        "error": "#ff8f80",
        "running": "#7dbcf5",
    },
    "amber-light": {
        "bg": "#f3f3f2",
        "panel": "#ffffff",
        "sel": "#e9e6e0",
        "text": "#1b1b1d",
        "muted": "#5f5f67",
        "line": "#d3d3cf",
        "accent": "#9a5200",
        "on-accent": "#ffffff",
        "ok": "#1c6b3a",
        "waiting": "#8b3a74",
        "warning": "#7a5b00",
        "error": "#b3261e",
        "running": "#1f5fbf",
    },
    "contrast": {
        "bg": "#000000",
        "panel": "#0b0b0f",
        "sel": "#1f1a33",
        "text": "#ffffff",
        "muted": "#d6d3e6",
        "line": "#8d88a8",
        "accent": "#c4b0ff",
        "on-accent": "#000000",
        "ok": "#7dffb4",
        "waiting": "#ffb27a",
        "warning": "#ffd37a",
        "error": "#ff9a9a",
        "running": "#8cc8ff",
    },
}
HIGH_CONTRAST = frozenset({"contrast"})
RENAMED = {"warn": "warning", "bad": "error"}  # the old token names, for the hint

ALIASES: dict[str, tuple[str, ...]] = {
    "bg": ("--bg",),
    "panel": ("--panel",),
    "text": ("--text", "--fg"),
    "muted": ("--muted", "--mut"),
    "line": ("--line",),
    "accent": ("--accent", "--acc"),
    "ok": ("--ok",),
    "waiting": ("--waiting",),
    "warning": ("--warning",),
    "error": ("--error",),
    "running": ("--running",),
}

# (foreground token, background token, what it is) - every pair a person must be able to read
PAIRS = (
    ("text", "bg", "body text on the page"),
    ("text", "panel", "body text on a panel"),
    ("muted", "bg", "secondary text on the page"),
    ("muted", "panel", "secondary text on a panel"),
    ("on-accent", "accent", "text on an accent button"),
    ("ok", "panel", "ok state on a panel"),
    ("waiting", "panel", "waiting state on a panel"),
    ("warning", "panel", "warning state on a panel"),
    ("error", "panel", "error state on a panel"),
    ("running", "panel", "running state on a panel"),
    ("accent", "panel", "accent on a panel"),
)
RAISED = (
    ("text", "raise", "body text on a raised surface"),
    ("muted", "raise", "secondary text on a raised surface"),
)


class ThemeError(ValueError):
    """A theme was not acceptable; the message says what to fix."""


@dataclass(frozen=True, slots=True)
class Theme:
    """One theme: its name, where it came from and a complete token set."""

    name: str
    source: str  # builtin | project | user
    tokens: dict[str, str]
    path: str = ""

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON view."""
        view: dict[str, Any] = {"name": self.name, "source": self.source, "tokens": self.tokens}
        if self.path:
            view["path"] = self.path
        return view


def css_variables(tokens: Mapping[str, str]) -> dict[str, str]:
    """Return every CSS variable a page can use for *tokens*: ``--kdx-*`` plus the aliases."""
    variables: dict[str, str] = {}
    for token, value in tokens.items():
        variables[f"--kdx-{token}"] = value
        for alias in ALIASES.get(token, ()):
            variables[alias] = value
    return variables


def css_text(theme: Theme) -> str:
    """Return *theme* as a ``:root`` rule a page can include."""
    return f"/* theme: {theme.name} */\n{root_rule(theme.tokens)}"


def root_rule(tokens: Mapping[str, str], indent: str = "") -> str:
    """Return *tokens* as one ``:root`` rule, with the colour scheme the browser draws in."""
    scheme = "dark" if luminance(tokens["bg"]) < 0.18 else "light"
    lines = [f"  {name}: {value};" for name, value in css_variables(tokens).items()]
    body = [":root {", *lines, f"  color-scheme: {scheme};", "}"]
    return "\n".join(indent + line for line in body) + "\n"


def _clean_tokens(raw: Mapping[str, Any], where: str) -> dict[str, str]:
    tokens: dict[str, str] = {}
    for name, value in raw.items():
        if name not in TOKENS and name not in OPTIONAL:
            fix = (
                f"did you mean {RENAMED[name]!r}?"
                if name in RENAMED
                else f"known: {', '.join((*TOKENS, *OPTIONAL))}"
            )
            raise ThemeError(f"{where}: unknown token {name!r}; {fix}")
        text = str(value).strip()
        if problem := value_problem(str(name), text):
            raise ThemeError(f"{where}: {name} must be {problem}, not {text!r}")
        tokens[str(name)] = clean_value(str(name), text)
    return tokens


def parse_theme(text: str, suffix: str, where: str) -> dict[str, str]:
    """Read the tokens a ``.css`` or ``.json`` theme sets (not yet completed)."""
    if len(text.encode("utf-8")) > MAX_THEME_BYTES:
        raise ThemeError(f"{where}: larger than {MAX_THEME_BYTES} bytes")
    if suffix == ".json":
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ThemeError(f"{where}: not valid JSON ({exc})") from exc
        if not isinstance(data, Mapping):
            raise ThemeError(f"{where}: must be a JSON object")
        raw = data.get("tokens", data)
        if not isinstance(raw, Mapping):
            raise ThemeError(f"{where}: 'tokens' must be an object")
        return _clean_tokens({k: v for k, v in raw.items() if k != "name"}, where)
    found = {match.group(1): match.group(2) for match in _DECLARATION.finditer(text)}
    if not found:
        raise ThemeError(f"{where}: no --kdx-* declaration found")
    return _clean_tokens(found, where)


def complete(partial: Mapping[str, str]) -> dict[str, str]:
    """Return *partial* with every missing token taken from the default theme."""
    tokens = {**BUILTIN[DEFAULT_THEME], **partial}
    return {**derived(tokens), **tokens}


def derived(tokens: Mapping[str, str]) -> dict[str, str]:
    """Return the :data:`OPTIONAL` tokens a theme gets when it does not set them."""
    panel, sel = _channels(tokens["panel"]), _channels(tokens["sel"])
    between = "".join(f"{round((a + b) / 2):02x}" for a, b in zip(panel, sel, strict=True))
    radius = tokens.get("radius", "8px")
    return {
        "raise": f"#{between}",
        "love": tokens["error"],
        "veil": "#00000073",
        "radius": radius,
        "font": DEFAULT_FONT,
        "font-size": "14px",
        "btn-radius": button_corner(radius),
        "btn-weight": "600",
        "btn-border": "1px",
        "shadow": "#00000066",
    }


def _channels(color: str) -> list[int]:
    digits = color.lstrip("#")
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return [int(digits[i : i + 2], 16) for i in (0, 2, 4)]


def luminance(color: str) -> float:
    """Return the WCAG 2 relative luminance of a ``#rgb``/``#rrggbb`` colour (0 to 1)."""
    channels = [channel / 255 for channel in _channels(color)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(foreground: str, background: str) -> float:
    """Return the WCAG 2 contrast ratio of two ``#rgb``/``#rrggbb`` colours (1 to 21)."""
    first, second = luminance(foreground), luminance(background)
    light, dark = max(first, second), min(first, second)
    return (light + 0.05) / (dark + 0.05)


def check_theme(tokens: Mapping[str, str], level: str = "AA") -> list[dict[str, Any]]:
    """Return one row per readable pair: ``ok`` is whether it meets the level (AA 4.5, AAA 7).

    A pair of an optional token counts only when the theme sets that token itself; the love
    mark is a shape, not text, so 3:1 is enough for it.
    """
    if level not in ("AA", "AAA"):
        raise ThemeError("level must be AA or AAA")
    need = 7.0 if level == "AAA" else 4.5
    rows: list[dict[str, Any]] = []
    pairs = [(*pair, need) for pair in PAIRS]
    own = {name for name, value in derived(tokens).items() if tokens.get(name, value) != value}
    pairs += [(*pair, need) for pair in RAISED if "raise" in own]
    pairs += [("love", "panel", "the love mark on a panel", 3.0)] if "love" in own else []
    for fore, back, what, least in pairs:
        ratio = round(contrast_ratio(tokens[fore], tokens[back]), 2)
        rows.append(
            {
                "pair": f"{fore} on {back}",
                "what": what,
                "ratio": ratio,
                "need": least,
                "ok": ratio >= least,
            }
        )
    return rows


class ThemeStore:
    """Finds themes in the built-in set, the project folder and the person's folder."""

    def __init__(self, project_dir: Path, user_dir: Path | None = None) -> None:
        self._folders = (("project", Path(project_dir)),) + (
            (("user", Path(user_dir)),) if user_dir is not None else ()
        )

    def themes(self) -> tuple[dict[str, Theme], list[str]]:
        """Return every usable theme by name, and a problem line for each file refused."""
        found = {n: Theme(n, "builtin", complete(t)) for n, t in BUILTIN.items()}
        problems: list[str] = []
        for source, folder in self._folders:
            try:
                files = sorted(folder.iterdir()) if folder.is_dir() else []
                files = [p for p in files if p.suffix in SUFFIXES and p.is_file()]
            except OSError as exc:
                problems.append(f"the {source} themes cannot be read: {type(exc).__name__}")
                continue
            for path in files:
                name = path.stem.lower()
                if not _NAME.match(name):
                    problems.append(f"{path.name}: the file name must be like 'my-theme'")
                    continue
                try:
                    partial = parse_theme(path.read_text(encoding="utf-8"), path.suffix, path.name)
                except ThemeError as exc:
                    problems.append(str(exc))
                    continue
                except (OSError, UnicodeDecodeError) as exc:  # its text names the whole path
                    problems.append(f"{path.name}: cannot be read ({type(exc).__name__})")
                    continue
                found[name] = Theme(name, source, complete(partial), str(path))
        return found, problems

    def get(self, name: str) -> Theme:
        """Return the theme called *name*, or raise :class:`ThemeError` listing the choices."""
        themes, _problems = self.themes()
        if name not in themes:
            raise ThemeError(f"no theme {name!r}; available: {', '.join(sorted(themes))}")
        return themes[name]
