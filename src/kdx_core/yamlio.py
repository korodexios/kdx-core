"""Read YAML that somebody else wrote without raising anything but ``yaml.YAMLError``.

The YAML twin of ``jsonio``: a text of a few thousand ``[`` makes PyYAML raise
``RecursionError``, which no ``except yaml.YAMLError`` catches.
"""

from __future__ import annotations

from typing import Any


def safe_load(text: str) -> Any:
    """Parse *text* with the safe loader; too deep nesting is a YAMLError like any other."""
    import yaml

    try:
        return yaml.safe_load(text)
    except RecursionError as exc:
        raise yaml.MarkedYAMLError(problem="nested too deeply") from exc
