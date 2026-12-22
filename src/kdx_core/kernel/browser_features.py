"""Browser features a module may ask for: camera, microphone, location, screen capture ...

Every answer of the daemon carries a ``Permissions-Policy`` that switches these off. A module
whose page really needs one (speech to text needs the microphone) names it in its manifest::

    [ui]
    permissions = ["microphone"]

and the daemon then allows exactly those features, for its own pages only (``=(self)``):
never for another site, never for a mount of uploaded files (those run sandboxed). The
browser still asks the person before the first use, and the console shows a red dot with the
device's name while one is in use (``static/device-indicator.js``). ``kdx status`` lists the
features in force and which module asked for them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

FEATURES: tuple[str, ...] = (
    "camera",
    "microphone",
    "geolocation",
    "display-capture",
    "midi",
    "payment",
    "usb",
    "serial",
    "bluetooth",
    "hid",
)


def policy(allowed: Iterable[str] = ()) -> str:
    """Return the Permissions-Policy value: *allowed* features for this origin, the rest off."""
    wanted = set(allowed)
    return ", ".join(f"{name}=(self)" if name in wanted else f"{name}=()" for name in FEATURES)


def declared(raw: Any) -> tuple[list[str], list[str]]:
    """Return the known features a ``[ui] permissions`` value names, and the unknown ones."""
    items = [
        str(item).strip().lower()
        for item in (raw if isinstance(raw, list) else [raw])
        if str(item or "").strip()
    ]
    return (
        [item for item in items if item in FEATURES],
        [item for item in items if item not in FEATURES],
    )


def requested(registry: Any) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Return ((feature, (modules asking for it)), ...) over the active modules' manifests."""
    asked: dict[str, list[str]] = {}
    for record in registry.active() if registry is not None else []:
        ui = record.spec.metadata.get("ui")
        if isinstance(ui, Mapping):
            for feature in declared(ui.get("permissions", []))[0]:
                asked.setdefault(feature, []).append(record.spec.name)
    return tuple((feature, tuple(by)) for feature, by in sorted(asked.items()))


def browser_summary(asked: Any) -> str:
    """Return the ``kdx status`` line: each opened feature with the modules that asked for it."""
    rows = dict(asked or {})
    if not rows:
        return "camera, microphone, location ... off"
    return "; ".join(f"{name} on for {', '.join(by)}" for name, by in sorted(rows.items()))
