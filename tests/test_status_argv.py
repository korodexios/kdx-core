"""The status snapshot never shows a secret from the daemon's command line.

Any viewer may read /api/v1/status. A daemon started with '--ipc-token SECRET' (the shared
admin token) handed that token to every viewer in runtime.argv: viewer -> admin.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from kdx_core.kernel.chassis import Chassis, ChassisOptions


def test_the_reported_argv_masks_secret_flags_and_url_passwords(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "kdx",
            "--ipc-token",
            "ADMIN-SECRET-1",
            "--api-key=KEY-SECRET-2",
            "--target",
            "http://bob:URL-SECRET-3@host:1/x",
            "--home",
            "/srv/app",
            "run",
        ],
    )
    chassis = Chassis.create(ChassisOptions(home=tmp_path, environ={}, install_signals=False))
    try:
        argv = chassis.health_report()["runtime"]["argv"]
    finally:
        chassis.shutdown()
    text = json.dumps(argv)
    for secret in ("ADMIN-SECRET-1", "KEY-SECRET-2", "URL-SECRET-3"):
        assert secret not in text, f"{secret} reached the status snapshot"
    assert argv[0] == "kdx" and "--home" in argv and "/srv/app" in argv and argv[-1] == "run"
