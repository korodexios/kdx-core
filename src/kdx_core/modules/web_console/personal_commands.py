"""The personal half of ``kdx ui``: layout, look and menu.

Everything a person can change in the shell's Settings area is also here, so a terminal (or a
script, or an AI agent) can set it: ``kdx ui layout`` (window shape), ``kdx ui look`` (accent
colour, density, font size, start area) and ``kdx ui menu`` (order, hide, rename, favourites).
The preference store and the signed-in user come from the module, so this file holds no state.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from ...cli.render import dump_json, print_key_values, tr, write_line
from ...constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ...kernel.i18n import N_
from ...kernel.ui_personal import (
    AUTO_PANES,
    DENSITIES,
    FONT_SIZES,
    PANE_LIMITS,
    PANES,
    RIBBON_MODES,
    SPLIT_MODES,
    TAB_MODES,
    PrefsError,
)
from ...kernel.ui_prefs import PrefsStore
from ...kernel.ui_theme import BUILTIN, contrast_ratio
from . import status_look
from .view_commands import VIEW_ARGS, view_change

StoreFn = Callable[[], PrefsStore]
UserFn = Callable[[CliRequest], "str | None"]
PREFS_ARGS = (
    CliArgument(("--json",), dest="as_json", action="store_true", help="Emit JSON."),
    CliArgument(
        ("--user",),
        dest="user",
        metavar="NAME",
        help="Whose preferences (default: the signed-in user, else 'default').",
    ),
)
LOOK_KEYS = ("accent", "density", "font_size", "start_area")


def accent_contrast(accent: str) -> dict[str, float]:
    """Return the accent's contrast ratio on the background of each built-in theme."""
    return {
        name: round(contrast_ratio(accent, tokens["bg"]), 2) for name, tokens in BUILTIN.items()
    }


def pane_list(value: Any) -> list[str]:
    """Return the panes named in a comma list ('all' means every pane)."""
    words = [word.strip() for word in str(value or "").split(",") if word.strip()]
    if "all" in words:
        return list(PANES)
    unknown = [word for word in words if word not in PANES]
    if unknown:
        raise ValueError(f"unknown pane(s): {', '.join(unknown)}; use {', '.join(PANES)} or all")
    return words


def _words(value: Any) -> list[str]:
    return [word.strip() for word in str(value or "").split(",") if word.strip()]


def _overlay_key(target: str) -> tuple[str, str]:
    """'area' names an area (section nav); 'area/panel' one of its panels (section panels)."""
    if "/" in target:
        area, panel = target.split("/", 1)
        return "panels", f"{area}.{panel}"
    return "nav", target


class Personal:
    """Handlers of ``kdx ui layout|look|menu`` over one preference store."""

    def __init__(self, store: StoreFn, user: UserFn) -> None:
        self._store = store
        self._user = user

    def _done(self, request: CliRequest, value: Any) -> int:
        if request.flag("as_json"):
            dump_json(value)
        else:
            write_line(f"{TAG_OK} " + json.dumps(value, ensure_ascii=False))
        return int(ExitCode.SUCCESS)

    def _patch(self, request: CliRequest, change: dict[str, Any]) -> dict[str, Any] | None:
        try:
            return self._store().patch(self._user(request), change)
        except (ValueError, PrefsError) as exc:
            write_line(f"{TAG_ERROR} {exc}")
            return None

    # -- layout ----------------------------------------------------------------------

    def layout_show(self, request: CliRequest) -> int:
        layout = self._store().load(self._user(request))["layout"]
        if request.flag("as_json"):
            dump_json(layout)
        elif not layout:
            write_line(tr("{note} no layout stored; the shell uses its defaults.", note=TAG_NOTE))
        else:
            print_key_values([(k, json.dumps(v, ensure_ascii=False)) for k, v in layout.items()])
        return int(ExitCode.SUCCESS)

    def layout_set(self, request: CliRequest) -> int:
        try:
            current = self._store().load(self._user(request))["layout"]
            change: dict[str, Any] = {}
            sizes = {p: int(v) for p in PANE_LIMITS if (v := request.option(p)) is not None}
            if sizes:
                change["sizes"] = sizes
            change.update(view_change(request, current.get("views", {})))
            hidden, shown = pane_list(request.option("hide")), pane_list(request.option("show"))
            if hidden or shown:
                # hide first, then show: "--hide all --show side" leaves only the side list
                change["hidden"] = [
                    pane
                    for pane in PANES
                    if (pane in current.get("hidden", []) or pane in hidden) and pane not in shown
                ]
                # a pane shown by name stays on screen even while it holds nothing
                change["shown"] = [
                    pane
                    for pane in AUTO_PANES
                    if (pane in current.get("shown", []) or pane in shown) and pane not in hidden
                ]
        except ValueError as exc:
            write_line(f"{TAG_ERROR} {exc}")
            return int(ExitCode.USAGE_ERROR)
        docked = [*current.get("docked", []), *(str(d) for d in request.option("dock") or ())]
        undocked = {str(d) for d in request.option("undock") or ()}
        if request.option("dock") or undocked:
            change["docked"] = [d for d in dict.fromkeys(docked) if d not in undocked]
        for name in ("ribbon", "split", "tabs"):
            if request.option(name):
                change[name] = str(request.option(name))
        if not change:
            write_line(
                f"{TAG_ERROR} nothing to change: give --side, --bottom, --inspector, "
                "--hide, --show, --ribbon, --split, --tabs, --dock or --undock"
            )
            return int(ExitCode.USAGE_ERROR)
        prefs = self._patch(request, {"layout": change})
        return int(ExitCode.USAGE_ERROR) if prefs is None else self._done(request, prefs["layout"])

    def layout_reset(self, request: CliRequest) -> int:
        """Forget the window shape; favourites are part of the menu, so they stay."""
        store, user = self._store(), self._user(request)
        favorites = store.load(user)["layout"].get("favorites", [])
        prefs = store.reset(user, ("layout",))
        if favorites:
            prefs = store.patch(user, {"layout": {"favorites": favorites}})
        if request.flag("as_json"):
            dump_json(prefs["layout"])
        else:
            write_line(f"{TAG_OK} layout forgotten")
        return int(ExitCode.SUCCESS)

    # -- look ------------------------------------------------------------------------

    def look(self, request: CliRequest) -> int:
        """Show the look settings, or change the ones given ('none' goes back to the default)."""
        change: dict[str, Any] = {}
        for name in LOOK_KEYS:
            value = request.option(name)
            if value is not None:
                change[name] = None if str(value) in ("none", "") else str(value)
        try:
            stored = self._store().load(self._user(request))["settings"]
            change.update(status_look.look_change(request, stored))
        except ValueError as exc:
            write_line(f"{TAG_ERROR} {exc}")
            return int(ExitCode.USAGE_ERROR)
        if not change:
            shown = {name: stored.get(name, "") for name in LOOK_KEYS}
            if request.flag("as_json"):
                dump_json({**shown, **status_look.look_view(stored)})
            else:
                print_key_values([(name, value or "-") for name, value in shown.items()])
            return int(ExitCode.SUCCESS)
        prefs = self._patch(request, {"settings": change})
        if prefs is None:
            return int(ExitCode.USAGE_ERROR)
        look: dict[str, Any] = {name: prefs["settings"].get(name, "") for name in LOOK_KEYS}
        look.update(status_look.look_view(prefs["settings"]))
        if change.get("accent"):
            look["accent_contrast"] = accent_contrast(look["accent"])
            note = status_look.accent_note(look["accent_contrast"])
            if note and not request.flag("as_json"):
                write_line(note)
        return self._done(request, look)

    # -- menu ------------------------------------------------------------------------

    def _menu_change(self, request: CliRequest, favorites: list[str]) -> dict[str, Any]:
        change: dict[str, Any] = {"nav": {}, "panels": {}}
        for index, area in enumerate(_words(request.option("order"))):
            change["nav"].setdefault(area, {})["order"] = index
        for flag, hidden in (("hide", True), ("show", None)):
            for target in _words(request.option(flag)):
                section, name = _overlay_key(target)
                change[section].setdefault(name, {})["hidden"] = hidden
        for pair in request.option("rename") or ():
            target, _, label = str(pair).partition("=")
            section, name = _overlay_key(target.strip())
            change[section].setdefault(name, {})["label"] = label.strip() or None
        wanted = [*favorites, *(str(f) for f in request.option("favorite") or ())]
        dropped = {str(f) for f in request.option("unfavorite") or ()}
        if request.option("favorite") or dropped:
            change["layout"] = {"favorites": [f for f in dict.fromkeys(wanted) if f not in dropped]}
        return {section: value for section, value in change.items() if value}

    def menu(self, request: CliRequest) -> int:
        """Show or change the order, visibility and names of areas and panels, and favourites."""
        current = self._store().load(self._user(request))
        change = self._menu_change(request, list(current["layout"].get("favorites", [])))
        if not change:
            shown = {
                "nav": current["nav"],
                "panels": current["panels"],
                "favorites": current["layout"].get("favorites", []),
            }
            if request.flag("as_json"):
                dump_json(shown)
            else:
                print_key_values(
                    [(k, json.dumps(v, ensure_ascii=False) if v else "-") for k, v in shown.items()]
                )
            return int(ExitCode.SUCCESS)
        prefs = self._patch(request, change)
        if prefs is None:
            return int(ExitCode.USAGE_ERROR)
        return self._done(
            request,
            {
                "nav": prefs["nav"],
                "panels": prefs["panels"],
                "favorites": prefs["layout"].get("favorites", []),
            },
        )


def _pixels(pane: str, what: str) -> CliArgument:
    low, high = PANE_LIMITS[pane]
    return CliArgument((f"--{pane}",), dest=pane, type="int", minimum=low, maximum=high, help=what)


LAYOUT_ARGS = (
    *VIEW_ARGS,
    _pixels("side", N_("Width of the side list in pixels.")),
    _pixels("bottom", N_("Height of the bottom panel in pixels.")),
    _pixels("inspector", N_("Width of the inspector in pixels.")),
    CliArgument(
        ("--hide",),
        dest="hide",
        metavar="PANES",
        help="Comma list to hide: " + ", ".join(PANES) + " (or 'all').",
    ),
    CliArgument(
        ("--show",),
        dest="show",
        metavar="PANES",
        help="Comma list to show (or 'all'); a shown bottom panel or inspector stays "
        "even when empty.",
    ),
    CliArgument(
        ("--dock",),
        dest="dock",
        action="append",
        metavar="AREA/PANEL",
        help="Pin a screen to the bottom panel (repeatable), e.g. activity/logs.",
    ),
    CliArgument(
        ("--undock",),
        dest="undock",
        action="append",
        metavar="AREA/PANEL",
        help="Take a screen out of the bottom panel (repeatable).",
    ),
    CliArgument(
        ("--ribbon",),
        dest="ribbon",
        choices=RIBBON_MODES,
        help="Ribbon with icons only or with labels.",
    ),
    CliArgument(
        ("--split",),
        dest="split",
        choices=SPLIT_MODES,
        help="Main surface in one pane (off) or two panes side by side or stacked.",
    ),
    CliArgument(
        ("--tabs",),
        dest="tabs",
        choices=TAB_MODES,
        help="Keep opened screens as tabs (on) or show one screen at a time (off).",
    ),
)
LOOK_ARGS = (
    CliArgument(
        ("--accent",),
        dest="accent",
        metavar="COLOUR",
        help="Accent colour like #5b3fd1 ('none': the theme's own).",
    ),
    CliArgument(
        ("--density",), dest="density", choices=(*DENSITIES, "none"), help="Room between lines."
    ),
    CliArgument(
        ("--font-size",), dest="font_size", choices=(*FONT_SIZES, "none"), help="Size of the text."
    ),
    CliArgument(
        ("--start",),
        dest="start_area",
        metavar="AREA",
        help="Area the shell opens on: home, an area id, or last.",
    ),
    *status_look.STATE_ARGS,
)
MENU_ARGS = (
    CliArgument(
        ("--order",),
        dest="order",
        metavar="AREAS",
        help="Comma list of area ids in the order the ribbon shows them.",
    ),
    CliArgument(
        ("--hide",),
        dest="hide",
        metavar="TARGETS",
        help="Comma list of areas (or AREA/PANEL) to hide.",
    ),
    CliArgument(
        ("--show",),
        dest="show",
        metavar="TARGETS",
        help="Comma list of areas (or AREA/PANEL) to show again.",
    ),
    CliArgument(
        ("--rename",),
        dest="rename",
        action="append",
        metavar="TARGET=LABEL",
        help="Give an area or AREA/PANEL your own name (empty label: the original).",
    ),
    CliArgument(
        ("--favorite",),
        dest="favorite",
        action="append",
        metavar="AREA/PANEL",
        help="Pin a panel to Home.",
    ),
    CliArgument(
        ("--unfavorite",),
        dest="unfavorite",
        action="append",
        metavar="AREA/PANEL",
        help="Take a panel off Home.",
    ),
)


def personal_commands(module: str, store: StoreFn, user: UserFn) -> tuple[CliCommand, ...]:
    """Return ``kdx ui layout``, ``kdx ui look`` and ``kdx ui menu``."""
    handlers = Personal(store, user)

    def command(
        name: str, text: str, handler: Any, args: tuple[CliArgument, ...] = ()
    ) -> CliCommand:
        return CliCommand(
            name=name,
            help=text,
            module_name=module,
            handler=handler,
            show_in_wizard=False,
            args=(*args, *PREFS_ARGS),
        )

    return (
        CliCommand(
            name="layout",
            module_name=module,
            show_in_wizard=False,
            help="Show or change the shape of the window: pane sizes, hidden panes, ribbon mode.",
            subcommands=(
                command("show", N_("Show the stored window layout."), handlers.layout_show),
                command(
                    "set",
                    N_("Change pane sizes, hide or show panes, pick the ribbon mode."),
                    handlers.layout_set,
                    LAYOUT_ARGS,
                ),
                command("reset", N_("Forget the stored window layout."), handlers.layout_reset),
            ),
        ),
        command(
            "look",
            N_("Show or change the look: accent colour, density, font size, start area."),
            handlers.look,
            LOOK_ARGS,
        ),
        command(
            "menu",
            N_(
                "Show or change the menu: order, hidden or renamed areas and panels, "
                "favourites on Home."
            ),
            handlers.menu,
            MENU_ARGS,
        ),
    )
