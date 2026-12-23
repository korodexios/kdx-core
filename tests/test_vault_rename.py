"""A sealed secret follows a new setting name, and the vault a new folder name."""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.security import keystore
from kdx_core.security.vault import VAULT_NAME, Vault, VaultError

from .test_ipc import base_args
from .test_vault import SECRET, _kdx, _loaded

OLD, NEW = "modules.pears.api_key", "modules.apples.api_key"


@pytest.fixture(autouse=True)
def _keys_outside_the_project(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path_factory.mktemp("keys")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("APPDATA", str(home))  # the key home on Windows
    keystore.forget()


@pytest.fixture()
def vault(project_root: Path) -> Vault:
    made = Vault(project_root / VAULT_NAME)
    made.put({OLD: SECRET, "core.ipc.token": "stays"})
    return made


def test_a_secret_moves_to_the_new_name_unseen(
    vault: Vault, project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _kdx(project_root, capsys, "secrets", "move", OLD, NEW)
    assert code == 0
    assert NEW in out and SECRET not in out
    assert vault.values() == {NEW: SECRET, "core.ipc.token": "stays"}
    assert _loaded(project_root).get_str(NEW) == SECRET


@pytest.mark.parametrize(
    ("old", "new", "says"),
    [
        ("modules.gone.api_key", NEW, "is not sealed"),
        (OLD, "core.ipc.token", "is sealed already"),
        (OLD, OLD, "is sealed already"),
        (OLD, "modules.apples.colour", "not a secret"),
        (OLD, "..api_key", "not a setting"),
    ],
)
def test_a_move_that_would_lose_or_show_a_secret_is_refused(
    vault: Vault,
    project_root: Path,
    capsys: pytest.CaptureFixture[str],
    old: str,
    new: str,
    says: str,
) -> None:
    before = vault.path.read_bytes()
    code, out = _kdx(project_root, capsys, "secrets", "move", old, new)
    assert code != 0
    assert says in out
    assert vault.path.read_bytes() == before


def renamed(project_root: Path) -> Path:
    home = project_root.with_name(f"{project_root.name}-apples")
    project_root.rename(home)
    keystore.forget()
    return home


def test_the_vault_follows_the_folder(
    vault: Vault, project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old_key = keystore.locate(vault.key_name())
    home = renamed(project_root)
    capsys.readouterr()
    assert main([*base_args(home), "secrets", "rekey"]) == 0
    out = capsys.readouterr().out
    assert SECRET not in out and home.name in out
    moved = Vault(home / VAULT_NAME)
    assert moved.key_name() == home.name
    assert moved.values() == {OLD: SECRET, "core.ipc.token": "stays"}
    assert old_key is not None and old_key.path.exists()  # another copy may still need it
    capsys.readouterr()
    before = moved.path.read_bytes()
    assert main([*base_args(home), "secrets", "rekey"]) == 0  # nothing to do the second time
    assert moved.path.read_bytes() == before


def test_a_vault_that_does_not_open_keeps_its_key(vault: Vault, project_root: Path) -> None:
    found = keystore.locate(vault.key_name())
    assert found is not None
    home = renamed(project_root)
    found.path.unlink()
    moved = Vault(home / VAULT_NAME)
    before = moved.path.read_bytes()
    with pytest.raises(VaultError):
        moved.rekey(home.name)
    assert moved.path.read_bytes() == before
    assert keystore.locate(home.name) is None


def test_no_vault_is_said(project_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _kdx(project_root, capsys, "secrets", "rekey")
    assert code == 0
    assert "nothing is sealed" in out
