"""The service definition macOS reads (launchd)."""

from __future__ import annotations

import plistlib
from collections.abc import Sequence
from pathlib import Path
from xml.sax.saxutils import escape


def launchd_plist(
    label: str, command: Sequence[str], root: Path, log_dir: Path | None = None
) -> str:
    arguments = "\n".join(f"    <string>{escape(part)}</string>" for part in command)
    log = escape(str((log_dir or root / "var" / "log") / "launchd.log"))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{escape(label)}</string>
  <key>ProgramArguments</key>
  <array>
{arguments}
  </array>
  <key>WorkingDirectory</key>
  <string>{escape(str(root))}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <dict>
    <key>SuccessfulExit</key>
    <false/>
  </dict>
  <key>StandardOutPath</key>
  <string>{log}</string>
  <key>StandardErrorPath</key>
  <string>{log}</string>
</dict>
</plist>
"""


def runs_project(text: str, root: Path) -> bool:
    """Return True when the plist *text* is one of ours that runs the project in *root*."""
    try:
        agent = plistlib.loads(text.encode("utf-8"))
    except Exception:  # plistlib raises whatever the parser below it does
        return False
    if not isinstance(agent, dict) or agent.get("WorkingDirectory") != str(root):
        return False
    command = agent.get("ProgramArguments")
    return isinstance(command, list) and command[-3:] == ["--home", str(root), "run"]


__all__ = ["launchd_plist", "runs_project"]
