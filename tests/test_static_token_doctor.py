"""'kdx doctor' warns about a static shared admin token and points to named users.

core.ipc.token set in the configuration is one admin password for everyone: whoever holds
it is admin, it never expires, and the audit log names nobody but 'owner'. Before, doctor
said nothing about it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.cli.entry import main

from .test_ipc import base_args


def _doctor(project_root: Path, capsys: pytest.CaptureFixture[str]) -> str:
    capsys.readouterr()
    main([*base_args(project_root), "doctor"])
    return capsys.readouterr().out


def test_doctor_warns_about_a_static_admin_token(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "static admin token" not in _doctor(project_root, capsys)
    (project_root / "kdx.local.yml").write_text(
        "core:\n  ipc:\n    token: a-static-shared-secret\n", encoding="utf-8"
    )
    report = _doctor(project_root, capsys)
    assert "static admin token" in report and "kdx users add" in report
    assert "a-static-shared-secret" not in report
