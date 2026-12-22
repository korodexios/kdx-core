"""What a short command must not pay for: unused libraries and repeated catalogue lookups."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

PROBE = """
import gettext, json, sys
calls = []
real = gettext.find
gettext.find = lambda *a, **k: (calls.append(1), real(*a, **k))[1]
from kdx_core.cli.entry import main
code = main(["--home", sys.argv[1], "modules", "list"])
loaded = [name for name in ("asyncio", "rich.console") if name in sys.modules]
sys.stderr.write("PROBE " + json.dumps([code, loaded, len(calls)]))
"""


def test_a_short_command_skips_asyncio_rich_and_repeated_lookups(project_root: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-c", PROBE, str(project_root)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    code, loaded, lookups = json.loads(done.stderr.rsplit("PROBE ", 1)[1])
    assert code == 0
    assert loaded == [], f"imported though unused: {loaded}"
    assert lookups < 40, f"{lookups} catalogue searches"
