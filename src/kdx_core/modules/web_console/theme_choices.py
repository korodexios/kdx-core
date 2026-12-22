"""The themes a person can choose, as the shell lists them.

Each entry carries the colour of its panel, so the browser can check a status colour against
every theme the person may switch to (3:1), the same rule the server applies to a stored colour.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...kernel.ui_theme import HIGH_CONTRAST, Theme


def choices(available: Mapping[str, Theme]) -> list[dict[str, Any]]:
    """Return one entry per theme, by name."""
    return [
        {
            "name": name,
            "source": theme.source,
            "high_contrast": name in HIGH_CONTRAST,
            "panel": theme.tokens["panel"],
        }
        for name, theme in sorted(available.items())
    ]
