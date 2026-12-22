"""Changing core.security.level moves the config secrets at once, both ways.

standard -> basic puts the sealed secrets back into kdx.local.yml; basic -> standard (or
strict) seals the clear ones again. Nothing is lost on the way and no command is needed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.config.layered import LayeredConfig
from kdx_core.security.vault import VAULT_NAME

from .test_ipc import base_args

SECRET = "level-secret-456"


def _kdx(project_root: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> int:
    capsys.readouterr()
    code = main([*base_args(project_root), *argv])
    capsys.readouterr()
    return code


def _token(project_root: Path) -> str:
    local = project_root / "kdx.local.yml"
    return LayeredConfig.load(local_config_file=local).get_str("core.ipc.token", "")


def test_the_level_moves_secrets_both_ways(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    local, vault = project_root / "kdx.local.yml", project_root / VAULT_NAME
    assert _kdx(project_root, capsys, "config", "set", "core.ipc.token", SECRET) == 0
    assert vault.exists() and _token(project_root) == SECRET
    assert _kdx(project_root, capsys, "config", "set", "core.security.level", "basic") == 0
    assert not vault.exists() and SECRET in local.read_text(encoding="utf-8")
    assert _token(project_root) == SECRET
    assert _kdx(project_root, capsys, "config", "set", "core.security.level", "strict") == 0
    assert vault.exists() and SECRET not in local.read_text(encoding="utf-8")
    assert "level: strict" in local.read_text(encoding="utf-8")
    assert _token(project_root) == SECRET
