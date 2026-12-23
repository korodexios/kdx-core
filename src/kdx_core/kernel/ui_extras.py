"""What a module adds to the shell beyond its panels, and the checks that name a mistake's fix.

These are optional parts of a ``[ui]`` table (see :mod:`.ui_manifest` for the panels)::

    [ui]
    title = "Library"
    icon = "folder"                       # one of ICONS; an unknown name is reported
    help = "Your books: search, borrow, return."   # the area's one-line purpose (Home, Help)
    position = "bottom"                   # the area sits at the foot of the ribbon
    counts = "/api/v1/library/counts"     # a route answering {"<state>": <int>}, for the menu

    [[ui.cards]]                          # Home cards: one number each, a click opens a panel
    id = "overdue"
    label = "Books overdue"
    source = "/api/v1/library/stats"
    path = "overdue"
    kind = "number"                       # text, number, bytes, duration, time
    states = { "0" = "ok", ">0" = "waiting" }   # value or range -> a state word
    opens = "loans"                       # a panel id of this module

and, per panel, ``terminal = "kdx library loans --json"`` (the same screen from a terminal,
shown under the panel) and ``heading = "Reports"`` (panels with one heading are listed together
in the side list).

With an ``i18n`` domain the module's entry also carries ``messages`` (``{msgid: msgstr}`` of the
page language): the shell reads chip values, keys and argument help of that module from it.

A key the core does not know is reported with the closest known one, so a typo such as
``titel`` does not vanish silently.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable, Mapping
from typing import Any

from . import ui_cells
from .browser_features import FEATURES, declared
from .ui_states import RENAMED, state_fields
from .users import ROLES

ICONS = (
    "home",
    "list",
    "document",
    "folder",
    "search",
    "task",
    "shield",
    "chip",
    "pulse",
    "chart",
    "database",
    "bell",
    "user",
    "play",
    "system",
    "settings",
    "module",
    "star",
    "help",
)
"""The icon names every renderer draws; ``module`` is the fallback."""
AREA_POSITIONS = ("top", "bottom")
CARD_KINDS = ("text", "number", "bytes", "duration", "time")
MAX_CARDS = 8
MAX_LINE = 160
AREA_KEYS = (
    "title",
    "icon",
    "order",
    "nav",
    "i18n",
    "panels",
    "sections",
    "position",
    "counts",
    "help",
    "cards",
    "permissions",
)
PANEL_KEYS = (
    "id",
    "type",
    "title",
    "help",
    "refresh",
    "refresh_on",
    "dock",
    "locked",
    "role",
    "terminal",
    "heading",
    "status",
    "counts",
    "technical",
    "show",
    "source",
    "path",
    "columns",
    "actions",
    "detail",
    "text",
    "command",
    "args",
    "fields",
    "buttons",
    "module",
    "group",
    "src",
    "height",
    "bare",
    "cancel",
    "retry",
)
OWN_KEYS = dict.fromkeys(("reader", "pages", "search"), ("item", "empty"))
"""Keys only one type of panel reads."""
_IDENT = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
_PATH = re.compile(r"^[A-Za-z0-9_.\-]{0,128}$")


def unknown_keys(
    raw: Mapping[str, Any], known: Iterable[str], what: str, build: Any, ident: str = ""
) -> None:
    """Report each key the core does not read, with the nearest known one when there is one."""
    names = tuple(known)
    for name in sorted(str(key) for key in raw if str(key) not in names):
        near = (
            [RENAMED[name]]
            if RENAMED.get(name) in names
            else difflib.get_close_matches(name, names, n=1)
        )
        fix = f"; did you mean {near[0]!r}?" if near else f"; known keys: {', '.join(names)}"
        build.issue(f"{what} key {name!r} is not read{fix}", ident)


def line(value: Any, what: str, build: Any, ident: str) -> str:
    """Return *value* as one short line of text, or "" with an issue when it is not."""
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) > MAX_LINE or "\n" in text:
        build.issue(f"{what} must be one line of at most {MAX_LINE} characters", ident)
        return ""
    return text


def area(declaration: Mapping[str, Any], entry: dict[str, Any], build: Any, route: Any) -> None:
    """Add the optional area parts (icon check, help, position, counts, cards) to *entry*."""
    unknown_keys(declaration, AREA_KEYS, "[ui]", build)
    icon = entry.get("icon", "")
    if icon and icon not in ICONS:
        build.issue(f"ui.icon {icon!r} is not drawn; use one of {', '.join(ICONS)}")
        entry["icon"] = "module"
    about = line(declaration.get("help"), "ui.help", build, "")
    if about:
        entry["help"] = build.say(about)
    position = str(declaration.get("position") or "top")
    if position == "bottom":
        entry["position"] = position
    elif position != "top":
        build.issue(f"ui.position {position!r} is not one of {', '.join(AREA_POSITIONS)}")
    features, unknown = declared(declaration.get("permissions", []))
    if unknown:
        build.issue(
            f"ui.permissions {', '.join(unknown)}: not a browser feature; one of "
            f"{', '.join(FEATURES)}"
        )
    if features:
        entry["permissions"] = features
    counts = route(declaration.get("counts"), "ui.counts", build, "")
    if counts:
        entry["counts"] = counts
    words = build.messages(build.domain) if build.domain else {}
    if words:
        entry["messages"] = dict(words)  # the module's words for chips, keys and argument help
    ui_cells.check_opens(entry["panels"], build.module, build)
    cards = _cards(declaration.get("cards"), {p["id"] for p in entry["panels"]}, build, route)
    if cards:
        entry["cards"] = cards


def panel_extras(raw: Mapping[str, Any], panel: dict[str, Any], build: Any, ident: str) -> None:
    """Add a panel's terminal line and side-list heading, and report keys nobody reads."""
    own = OWN_KEYS.get(str(raw.get("type")), ())
    unknown_keys(raw, (*PANEL_KEYS, *own), "panel", build, ident)
    terminal = line(raw.get("terminal"), "terminal", build, ident)
    if terminal:
        panel["terminal"] = terminal  # a command line: never translated
    heading = line(raw.get("heading"), "heading", build, ident)
    if heading:
        panel["heading"] = build.say(heading)
    role = str(raw.get("role") or "")
    if role in ROLES:
        panel["role"] = role  # the least role that sees the panel; the manifest hides it below
    elif role:
        build.issue(f"panel role {role!r} is not one of {', '.join(ROLES)}", ident)


def _cards(raw: Any, panels: set[str], build: Any, route: Any) -> list[dict[str, Any]]:
    """Validate ``[[ui.cards]]``: one value each from a route, shown on Home."""
    if raw in (None, (), []):
        return []
    if not isinstance(raw, list | tuple):
        build.issue("ui.cards must be an array of tables")
        return []
    cards: list[dict[str, Any]] = []
    for item in raw[:MAX_CARDS]:
        card = _card(item, panels, build, route, {c["id"] for c in cards})
        if card:
            cards.append(card)
    if len(raw) > MAX_CARDS:
        build.issue(f"more than {MAX_CARDS} cards; the rest were ignored")
    return cards


def _card(
    item: Any, panels: set[str], build: Any, route: Any, seen: set[str]
) -> dict[str, Any] | None:
    if not isinstance(item, Mapping):
        build.issue("each [[ui.cards]] entry must be a table")
        return None
    ident = str(item.get("id") or "")
    if not _IDENT.match(ident) or ident in seen:
        build.issue(f"card id {ident!r} must be unique and look like 'overdue'")
        return None
    unknown_keys(
        item, ("id", "label", "source", "path", "kind", "states", "opens"), "card", build, ident
    )
    source = route(item.get("source"), "card source", build, ident)
    path = str(item.get("path") or "")
    if not source or not _PATH.match(path):
        build.issue("a card needs a source route and a dotted path into its answer", ident)
        return None
    card: dict[str, Any] = {
        "id": ident,
        "label": build.say(item.get("label") or ident),
        "source": source,
        "path": path,
    }
    kind = str(item.get("kind") or "text")
    if kind not in CARD_KINDS:
        build.issue(f"card kind {kind!r} is not one of {', '.join(CARD_KINDS)}", ident)
    elif kind != "text":
        card["kind"] = kind
    card.update(state_fields(item.get("states"), build, ident))
    opens = str(item.get("opens") or "")
    if opens and opens not in panels:
        build.issue(f"card opens {opens!r}, which is not a panel of this module", ident)
    elif opens:
        card["opens"] = opens
    return card
