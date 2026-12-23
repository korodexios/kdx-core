"""What the manifest tells a page beyond the modules: technical fields, and the frame.

The browser folds hashes, ETags, revisions and ids under "Technical details". It needs the
core's name patterns (:data:`~kdx_core.kernel.ui_status.TECHNICAL_PATTERNS`) and the
fields an admin chose to show to everyone (``core.ui.show_fields``); both travel in the
manifest as ``technical_fields`` so the shell never keeps a copy of the list. ``frame`` says how
many menus the project wants (``core.ui.frame``, ``core.ui.side_list``), ``console_home`` which
panel Home opens with (``core.ui.console_home``).
"""

from __future__ import annotations

from typing import Any

from ...config.ui_fields import (
    CONSOLE_HOME_KEY,
    SHOW_FIELDS_KEY,
    clean_show_fields,
    console_home_problem,
    frame_of,
)
from ...kernel.ui_status import TECHNICAL_PATTERNS


def _console_home(manifest: dict[str, Any], config: Any) -> str:
    """Return the panel Home opens with; a name no page has is an issue, and Home stays ours."""
    wanted = str(config.get(CONSOLE_HOME_KEY, "") or "").strip()
    problem = console_home_problem(wanted)
    if wanted and not problem:
        area, _, name = wanted.partition("/")
        for entry in manifest["modules"]:
            for panel in entry["panels"] if entry["module"] == area else ():
                if panel["id"] == name and panel.get("dock") != "bottom":
                    return wanted
        problem = f"{CONSOLE_HOME_KEY}: no loaded module has the panel {wanted!r}"
    if problem:
        manifest.setdefault("issues", []).append({"module": "web_console", "message": problem})
    return ""


def annotate(manifest: dict[str, Any], config: Any) -> dict[str, Any]:
    """Add ``technical_fields``, ``frame`` and ``console_home`` to *manifest*; return it."""
    manifest["technical_fields"] = {
        "patterns": list(TECHNICAL_PATTERNS),
        "show": clean_show_fields(config.get(SHOW_FIELDS_KEY, [])),
    }
    manifest["frame"] = frame_of(config)
    manifest["console_home"] = _console_home(manifest, config)
    return manifest
