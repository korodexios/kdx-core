"""Read YAML that somebody else wrote without raising anything but ``yaml.YAMLError``.

The YAML twin of ``jsonio``: a text of a few thousand ``[`` makes PyYAML raise
``RecursionError``, and a date that does not exist (``2024-13-45``) a plain ``ValueError``;
no ``except yaml.YAMLError`` catches either.
"""

from __future__ import annotations

from typing import Any


def safe_load(text: str) -> Any:
    """Parse *text* with the safe loader; what it cannot build is a YAMLError like any other."""
    import yaml

    try:
        return yaml.safe_load(text)
    except RecursionError as exc:
        raise yaml.MarkedYAMLError(problem="nested too deeply") from exc
    except (ValueError, LookupError, AttributeError, TypeError) as exc:  # '!!bool x' too
        problem = "a date, time or number that does not exist; put a text in quotes"
        raise yaml.MarkedYAMLError(problem=problem) from exc
