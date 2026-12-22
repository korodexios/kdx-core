"""Does a version fit a requirement such as '>=0.1,<1.0'?"""

from __future__ import annotations

import re

from ..version import parse_version

_REQUIREMENT_PATTERN = re.compile(r"^\s*(==|>=|<=|!=|>|<)?\s*([0-9][A-Za-z0-9._+-]*)\s*$")


def version_satisfies(version: str, requirement: str) -> bool:
    """Tell whether *version* fits a comma-separated specifier set such as '>=0.1,<1.0'."""
    try:
        left = parse_version(version).as_tuple()
    except ValueError:
        return False
    for clause in str(requirement).split(","):
        cleaned = clause.strip()
        if not cleaned:
            continue
        match = _REQUIREMENT_PATTERN.match(cleaned)
        if match is None:
            return False
        operator = match.group(1) or "=="
        try:
            right = parse_version(match.group(2)).as_tuple()
        except ValueError:
            return False
        comparisons = {
            "==": left == right,
            "!=": left != right,
            ">=": left >= right,
            "<=": left <= right,
            ">": left > right,
            "<": left < right,
        }
        if not comparisons[operator]:
            return False
    return True


__all__ = ["version_satisfies"]
