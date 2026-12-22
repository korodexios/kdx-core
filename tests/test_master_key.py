"""A master key is made on first need and kept by the OS key store when there is one.

Order: systemd-creds (Linux, sealed to this machine), DPAPI (Windows), Keychain (macOS),
else an owner-only file ~/.config/kdx/<name>.key. The key itself never sits in the project.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest

from kdx_core.security import keystore


@pytest.fixture(autouse=True)
def _own_config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("APPDATA", str(home))  # the key home on Windows
    keystore.forget()
    return home


def test_the_file_store_is_owner_only_and_stable(_own_config_home: Path) -> None:
    first = keystore.master_key("demo", wanted="file")
    again = keystore.master_key("demo", wanted="file")
    assert first.key == again.key and len(first.key) == keystore.KEY_BYTES
    assert first.store == "file" and first.path == _own_config_home / "kdx" / "demo.key"
    if os.name != "nt":  # Windows: owner-only by ACL (paths.restrict_to_owner), no POSIX mode
        assert stat.S_IMODE(first.path.stat().st_mode) == 0o600
        assert stat.S_IMODE(first.path.parent.stat().st_mode) == 0o700
    keystore.forget()
    assert keystore.master_key("demo").key == first.key, "an existing key wins over 'auto'"


def test_nothing_is_made_by_looking(_own_config_home: Path) -> None:
    assert keystore.locate("demo") is None
    assert keystore.master_key("demo", create=False) is None
    assert not (_own_config_home / "kdx").exists()


def test_a_missing_key_says_how_to_recover(_own_config_home: Path) -> None:
    made = keystore.master_key("demo", wanted="file")
    made.path.write_text("not base64 at all!", encoding="utf-8")
    keystore.forget()
    with pytest.raises(keystore.KeyStoreError) as caught:
        keystore.master_key("demo")
    assert "demo.key" in str(caught.value) and caught.value.hint


def _creds_work() -> bool:
    if shutil.which("systemd-creds") is None:
        return False
    probe = subprocess.run(
        ["systemd-creds", "--user", "encrypt", "--name=kdx-probe", "-", "-"],
        input=b"x",
        capture_output=True,
        check=False,
        timeout=20,
    )
    return probe.returncode == 0


@pytest.mark.skipif(not _creds_work(), reason="systemd-creds --user is not available here")
def test_auto_uses_systemd_creds_on_linux(_own_config_home: Path) -> None:
    made = keystore.master_key("demo")
    assert made.store == "systemd-creds" and made.path.suffix == ".cred"
    raw = made.path.read_bytes()
    assert made.key not in raw and keystore.base64.b64encode(made.key) not in raw
    keystore.forget()
    assert keystore.master_key("demo").key == made.key


def test_keychain_goes_through_the_security_tool(
    _own_config_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept: dict[str, bytes] = {}
    real = subprocess.run

    def fake(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if argv[0] != "security":  # e.g. icacls restricting the key file on Windows
            return real(argv, **kwargs)
        if argv[1] == "add-generic-password":
            kept[argv[argv.index("-s") + 1]] = argv[argv.index("-w") + 1].encode()
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        return subprocess.CompletedProcess(argv, 0, kept[argv[argv.index("-s") + 1]] + b"\n", b"")

    monkeypatch.setattr(keystore.subprocess, "run", fake)
    made = keystore.master_key("demo", wanted="keychain")
    assert made.store == "keychain" and "kdx-demo" in kept
    keystore.forget()
    assert keystore.master_key("demo").key == made.key


def test_status_names_the_level_and_the_key_store(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from kdx_core.cli.entry import main

    from .test_console_token import build
    from .test_ipc import base_args

    chassis = build(project_root)
    try:
        capsys.readouterr()
        main([*base_args(project_root), "status"])
        assert "level standard, master key not made yet" in capsys.readouterr().out
        made = keystore.master_key(keystore.project_key_name(project_root), wanted="file")
        main([*base_args(project_root), "status"])
        assert f"master key file ({made.path})" in capsys.readouterr().out
    finally:
        chassis.shutdown()
