"""What the sender and the receiver of weekly sums agree on.

The two are modules of their own, and modules never import each other.
"""

from __future__ import annotations

from typing import Final

SCHEMA: Final[int] = 1
ENDINGS: Final[tuple[str, ...]] = ("done", "refused", "failed", "cancelled", "left")
MAX_PROPERTIES: Final[int] = 4
A_FEW: Final[str] = "a few"
"""Stands for a count that is too low to be sent."""
MAX_MESSAGE: Final[int] = 4000

__all__ = ["A_FEW", "ENDINGS", "MAX_MESSAGE", "MAX_PROPERTIES", "SCHEMA"]
