"""What the manifest tells a page beyond the modules: technical fields, and the frame.

The browser folds hashes, ETags, revisions and ids under "Technical details". It needs the
core's name patterns (:data:`~kdx_core.kernel.ui_status.TECHNICAL_PATTERNS`) and the
fields an admin chose to show to everyone (``core.ui.show_fields``); both travel in the
manifest as ``technical_fields`` so the shell never keeps a copy of the list. ``frame`` says how
many menus the project wants (``core.ui.frame``, ``core.ui.side_list``).
"""

from __future__ import annotations

from typing import Any

from ...config.ui_fields import SHOW_FIELDS_KEY, clean_show_fields, frame_of
from ...kernel.ui_status import TECHNICAL_PATTERNS


def annotate(manifest: dict[str, Any], config: Any) -> dict[str, Any]:
    """Add ``technical_fields`` (``patterns``, ``show``) and ``frame`` to *manifest*; return it."""
    manifest["technical_fields"] = {
        "patterns": list(TECHNICAL_PATTERNS),
        "show": clean_show_fields(config.get(SHOW_FIELDS_KEY, [])),
    }
    manifest["frame"] = frame_of(config)
    return manifest
