"""The task definition Windows reads (Task Scheduler)."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from xml.sax.saxutils import escape

TASK = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{description}</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{account}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{account}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>3</Count>
    </RestartOnFailure>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{python}</Command>
      <Arguments>{arguments}</Arguments>
      <WorkingDirectory>{root}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _account(user: str) -> str:
    # The logon trigger needs DOMAIN\\user. The domain is a fact about the host, not
    # configuration, so it is read from the process environment like getpass reads it.
    domain = os.environ.get("USERDOMAIN", "").strip()
    return f"{domain}\\{user}" if domain else user


def task_xml(python: str, arguments: Sequence[str], root: Path, name: str, user: str) -> str:
    """Return the task that runs *python* with *arguments* in *root* when *user* logs on."""
    return TASK.format(
        description=escape(f"kdx daemon '{name}' for {root}"),
        account=escape(_account(user)),
        python=escape(python),
        # Task Scheduler splits the line the way CommandLineToArgvW does; list2cmdline is
        # its exact inverse, so a space, a quote, or a trailing backslash (a drive root) survives.
        arguments=escape(subprocess.list2cmdline(list(arguments))),
        root=escape(str(root)),
    )


__all__ = ["task_xml"]
