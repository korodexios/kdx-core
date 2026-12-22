"""Config secrets are sealed in kdx.local.vault at standard and strict, not kept in clear text.

Before, 'kdx config set' refused every secret ('put it in .env') and a secret written into
kdx.local.yml by hand stayed there in clear text without a word from 'kdx doctor'.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.config.layered import LayeredConfig
from kdx_core.security import keystore
from kdx_core.security.vault import VAULT_NAME, Vault, sealed_layer

from .test_ipc import base_args

SECRET = "s3cret-value-123"


@pytest.fixture(autouse=True)
def _own_config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("APPDATA", str(home))  # the key home on Windows
    keystore.forget()
    return home


def _kdx(project_root: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    capsys.readouterr()
    code = main([*base_args(project_root), *argv])
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _loaded(project_root: Path) -> LayeredConfig:
    local = project_root / "kdx.local.yml"
    if not local.exists():
        local.write_text("{}\n", encoding="utf-8")
    return LayeredConfig.load(local_config_file=local)


def test_config_set_seals_a_secret(project_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = _kdx(project_root, capsys, "config", "set", "core.ipc.token", SECRET)
    assert code == 0
    vault = project_root / VAULT_NAME
    assert SECRET.encode() not in vault.read_bytes()
    if os.name != "nt":  # Windows: owner-only by ACL (paths.restrict_to_owner), no POSIX mode
        assert stat.S_IMODE(vault.stat().st_mode) == 0o600
    local = project_root / "kdx.local.yml"
    assert not local.exists() or SECRET not in local.read_text(encoding="utf-8")
    assert _loaded(project_root).get_str("core.ipc.token") == SECRET
    code, out = _kdx(project_root, capsys, "secrets", "list")
    assert code == 0 and "core.ipc.token" in out and SECRET not in out
    _kdx(project_root, capsys, "config", "unset", "core.ipc.token")
    assert not vault.exists()


def test_basic_keeps_the_old_refusal(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project_root / "kdx.local.yml").write_text(
        "core:\n  security:\n    level: basic\n", encoding="utf-8"
    )
    code, out = _kdx(project_root, capsys, "config", "set", "core.ipc.token", SECRET)
    assert code != 0 and "secret" in out
    assert not (project_root / VAULT_NAME).exists()


def test_doctor_finds_clear_text_and_seal_moves_it(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    local = project_root / "kdx.local.yml"
    local.write_text(
        f"core:\n  ipc:\n    token: {SECRET}\n  log:\n    level: INFO\n", encoding="utf-8"
    )
    _, report = _kdx(project_root, capsys, "doctor")
    assert "kdx secrets seal" in report and "core.ipc.token" in report
    assert SECRET not in report
    code, _ = _kdx(project_root, capsys, "secrets", "seal")
    assert code == 0
    assert SECRET not in local.read_text(encoding="utf-8")
    assert "level: INFO" in local.read_text(encoding="utf-8"), "other keys stay"
    assert _loaded(project_root).get_str("core.ipc.token") == SECRET
    _, report = _kdx(project_root, capsys, "doctor")
    assert "kdx secrets seal" not in report


def test_a_vault_without_its_key_explains_the_way_back(
    project_root: Path, capsys: pytest.CaptureFixture[str], _own_config_home: Path
) -> None:
    _kdx(project_root, capsys, "config", "set", "core.ipc.token", SECRET)
    for path in (_own_config_home / "kdx").iterdir():
        path.unlink()
    keystore.forget()
    assert _loaded(project_root).get_str("core.ipc.token", "") == "", "no crash, no value"
    _, report = _kdx(project_root, capsys, "doctor")
    assert "kdx secrets reset" in report and "new machine" in report


def test_a_value_moved_to_another_key_does_not_open(project_root: Path) -> None:
    vault = Vault(project_root / VAULT_NAME)
    vault.put({"core.ipc.token": SECRET, "modules.demo.api_key": "other"})
    document = json.loads(vault.path.read_text(encoding="utf-8"))
    document["entries"]["modules.demo.api_key"] = document["entries"]["core.ipc.token"]
    vault.path.write_text(json.dumps(document), encoding="utf-8")
    assert _loaded(project_root).get_str("modules.demo.api_key", "") == ""
    assert "does not open" in sealed_layer({}, project_root / "kdx.local.yml")[1]
