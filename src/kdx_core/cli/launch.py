"""The console script: answers '--version' before the chassis is imported."""

from __future__ import annotations

import sys


def main() -> int:
    """Run 'kdx'; only a bare '--version' takes the short way."""
    if sys.argv[1:] == ["--version"]:
        from ..version import format_version

        print(format_version())
        return 0
    from .entry import main as run

    return run()
