"""What makes the GUI a person's own: the window shape (``layout``) and the look (``settings``).

:mod:`ui_prefs` stores the preferences; this module says which layout keys and look settings
exist and checks each value, so the browser, ``kdx ui look|menu|layout`` and a hand-edited file
all meet the same rules. A bad value is refused with a sentence that names the fix.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from ..config.ui_fields import SIDE_LISTS


class PrefsError(ValueError):
    """The preferences sent in were not acceptable; the message says what to fix."""


PANES = ("ribbon", "side", "bottom", "inspector")
PANE_LIMITS = {"side": (120, 600), "bottom": (60, 800), "inspector": (160, 700)}
RIBBON_MODES = ("icons", "labels")
SPLIT_MODES = ("off", "vertical", "horizontal")
TAB_MODES = ("off", "on")
"""Open screens as tabs: off (the default) shows one screen per area, picked in the side list."""
MODES = {
    "ribbon": RIBBON_MODES,
    "split": SPLIT_MODES,
    "tabs": TAB_MODES,
    "side_list": SIDE_LISTS,
}
"""The layout choices that are one word of a few."""
LAYOUT_KEYS = (
    "sizes",
    "hidden",
    "shown",
    "ribbon",
    "split",
    "tabs",
    "side_list",
    "open",
    "area",
    "favorites",
    "docked",
)
# panes that show only when they hold something; "shown" keeps them on screen while empty
AUTO_PANES = ("bottom", "inspector")
MAX_OPEN_NODES = 200
MAX_FAVORITES = 50
MAX_DOCKED = 12
MAX_TEXT = 200
DENSITIES = ("comfortable", "compact")
FONT_SIZES = ("small", "normal", "large")
TECHNICAL_MODES = ("folded", "shown")
"""Technical fields (hashes, ids, ETags) fold away by default; "shown" keeps them open."""
SETTING_KEYS = (
    "locale",
    "theme",
    "last_tab",
    "density",
    "start_area",
    "tour",
    "insights_line",
    "accent",
    "font_size",
    "technical",
    "states",
)
_KEY = re.compile(r"^[a-z][a-z0-9_.\-]{0,95}$")
_NODE_ID = re.compile(r"^[A-Za-z0-9_.:/\-]{1,96}$")
_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
_FAVORITE = re.compile(r"^[a-z][a-z0-9_\-]{0,63}/[A-Za-z0-9_.:\-]{1,96}$")


def text(value: Any, what: str) -> str:
    """Return *value* as one short line, or refuse it."""
    line = str(value).strip()
    if len(line) > MAX_TEXT or any(ord(ch) < 32 for ch in line):
        raise PrefsError(f"{what} must be one line of at most {MAX_TEXT} characters")
    return line


def key(value: Any, what: str) -> str:
    """Return *value* when it is a valid key (an area, a module, a form)."""
    name = str(value)
    if not _KEY.match(name):
        raise PrefsError(f"{what} {name!r} is not a valid key (lowercase letters, digits, . - _)")
    return name


# -- look ------------------------------------------------------------------------------


def _choice(name: str, value: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        raise PrefsError(f"settings.{name} must be one of: {', '.join(choices)}")
    return value


def setting(name: str, value: Any) -> str:
    """Return a clean look setting, or refuse an unknown name or a value it cannot take."""
    if name not in SETTING_KEYS:
        raise PrefsError(f"unknown setting {name!r}; known settings: {', '.join(SETTING_KEYS)}")
    if name == "states":
        raise PrefsError("settings.states is an object; see ui_state_look.validate_states")
    item = text(value, f"settings.{name}")
    if name == "accent" and not _COLOUR.match(item):
        raise PrefsError("settings.accent must be a colour like #5b3fd1")
    if name == "density":
        return _choice(name, item, DENSITIES)
    if name == "font_size":
        return _choice(name, item, FONT_SIZES)
    if name == "technical":
        return _choice(name, item, TECHNICAL_MODES)
    if name == "start_area" and item != "last":
        return key(item, "settings.start_area")
    return item.lower() if name == "accent" else item


def validate_settings(value: Any) -> dict[str, str]:
    """Return the clean ``settings`` section."""
    if value in (None, {}):
        return {}
    if not isinstance(value, Mapping):
        raise PrefsError("'settings' must be an object")
    return {
        str(name): setting(str(name), item)
        for name, item in value.items()
        if item not in (None, "")
    }


# -- window shape ----------------------------------------------------------------------


def _sizes(value: Any) -> dict[str, int]:
    if value in (None, {}):
        return {}
    if not isinstance(value, Mapping):
        raise PrefsError("layout.sizes must be an object of pixel sizes")
    clean: dict[str, int] = {}
    for pane, pixels in value.items():
        if pane not in PANE_LIMITS:
            raise PrefsError(
                f"layout.sizes: {pane!r} cannot be resized; use {', '.join(PANE_LIMITS)}"
            )
        low, high = PANE_LIMITS[str(pane)]
        if isinstance(pixels, bool) or not isinstance(pixels, int) or not low <= pixels <= high:
            raise PrefsError(f"layout.sizes.{pane} must be a whole number from {low} to {high}")
        clean[str(pane)] = pixels
    return clean


def _ids(value: Any, what: str, pattern: re.Pattern[str], limit: int) -> list[str]:
    """Return a list of unique ids, refusing a wrong shape, a bad id or too many."""
    if (
        not isinstance(value, list | tuple)
        or len(value) > limit
        or any(not isinstance(item, str) or not pattern.match(item) for item in value)
    ):
        raise PrefsError(f"{what} must be a list of at most {limit} ids")
    return list(dict.fromkeys(value))


def _mode(value: Any, what: str, modes: tuple[str, ...]) -> str:
    if value not in modes:
        raise PrefsError(f"{what} must be one of: {', '.join(modes)}")
    return str(value)


def validate_layout(value: Any) -> dict[str, Any]:
    """Validate the window shape; sizes outside a pane's limits are refused, not clamped."""
    if value in (None, {}):
        return {}
    if not isinstance(value, Mapping):
        raise PrefsError("'layout' must be an object")
    unknown = sorted(set(value) - set(LAYOUT_KEYS))
    if unknown:
        raise PrefsError(
            f"unknown layout key(s): {', '.join(unknown)}; known: {', '.join(LAYOUT_KEYS)}"
        )
    result: dict[str, Any] = {}
    sizes = _sizes(value.get("sizes"))
    if sizes:
        result["sizes"] = sizes
    hidden = value.get("hidden")
    if hidden not in (None, []):
        if not isinstance(hidden, list | tuple) or any(item not in PANES for item in hidden):
            raise PrefsError(f"layout.hidden must be a list of: {', '.join(PANES)}")
        result["hidden"] = [pane for pane in PANES if pane in hidden]
    shown = value.get("shown")
    if shown not in (None, []):
        if not isinstance(shown, list | tuple) or any(item not in AUTO_PANES for item in shown):
            raise PrefsError(f"layout.shown must be a list of: {', '.join(AUTO_PANES)}")
        result["shown"] = [pane for pane in AUTO_PANES if pane in shown]
    for name, modes in MODES.items():
        if value.get(name) not in (None, ""):
            result[name] = _mode(value[name], f"layout.{name}", modes)
    if value.get("open") not in (None, []):
        result["open"] = _ids(value["open"], "layout.open", _NODE_ID, MAX_OPEN_NODES)
    if value.get("favorites") not in (None, []):
        result["favorites"] = _ids(
            value["favorites"], "layout.favorites (AREA/PANEL)", _FAVORITE, MAX_FAVORITES
        )
    if value.get("docked") not in (None, []):
        result["docked"] = _ids(
            value["docked"], "layout.docked (AREA/PANEL)", _FAVORITE, MAX_DOCKED
        )
    if value.get("area") not in (None, ""):
        result["area"] = key(value["area"], "layout.area")
    return result
