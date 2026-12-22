"""The numbers a command takes: what argparse's own int and float let through is not enough.

An integer beyond 64 bits ends in an OverflowError in the queue's database, and 'nan' or 'inf'
compares with nothing: a task delayed by it never runs, a limit made of it limits nothing.
"""

from __future__ import annotations

import argparse
import math
from typing import Any


def whole_number(text: Any) -> int:
    """Read a whole number a database and a C library can hold too (64 bits)."""
    value = int(text)
    if not -(2**63) <= value < 2**63:
        raise argparse.ArgumentTypeError("the number is too large")
    return value


def finite_number(text: Any) -> float:
    """Read a number; 'nan' and 'inf' compare with nothing and wait for ever."""
    value = float(text)
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError(f"must be a finite number, got {value}")
    return value


# argparse names the type in its own message: "invalid int value"
whole_number.__name__, finite_number.__name__ = "int", "float"
