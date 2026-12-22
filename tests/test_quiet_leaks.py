"""Small ways out for a secret or a control code, each closed at its source."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kdx_core.cli.render import print_table, printable, write_line
from kdx_core.cli.systemd_unit import UnitOptions, unit_text
from kdx_core.config.layered import LayeredConfig
from kdx_core.config.secret_names import is_secret_key
from kdx_core.config.url_secrets import mask_url_credentials
from kdx_core.kernel.process_options import child_environment
from kdx_core.kernel.txn import TransactionManager, TxnOp
from kdx_core.security.age import (
    CHUNK,
    AgeError,
    decrypt_file,
    encrypt_file,
    new_identity,
    recipient_text,
)

posix = pytest.mark.skipif(os.name == "nt", reason="POSIX modes and links")


def test_the_terminal_shows_control_codes_instead_of_obeying(
    capsys: pytest.CaptureFixture[str],
) -> None:
    evil = "status\x1b[1A\x1b[2K\x07\u202eexe\x9b31m"
    write_line(evil, raw=True)
    print_table([[evil + "\nforged row"]], headers=("command",))
    said = capsys.readouterr().out
    assert not set(said) & {"\x1b", "\x07", "\u202e", "\x9b"}
    assert "\\x1b[1A" in said and "\\nforged row" in said
    assert printable("žltý\tkôň\n[✓]") == "žltý\tkôň\n[✓]"


def test_a_child_does_not_get_the_secrets_of_a_renamed_environment() -> None:
    LayeredConfig.load(
        environ={},
        cli_overrides={
            "core.env.prefix": "ORCHARD",
            "core.env.aliases": {"LEGACY_TOKEN": "core.ipc.token", "OLD_LEVEL": "core.log.level"},
        },
        prefix="ORCHARD",
    )
    given = {
        "ORCHARD_CORE__IPC__TOKEN": "a",
        "ORCHARD_MODULES__WEBHOOKS__SECRET": "b",
        "LEGACY_TOKEN": "c",
        "KDX_CORE__IPC__TOKEN": "d",
        "ORCHARD_CORE__LOG__LEVEL": "INFO",
        "OLD_LEVEL": "INFO",
        "PATH": "/bin",
    }
    kept = child_environment(None, environ=given)
    assert sorted(kept) == ["OLD_LEVEL", "ORCHARD_CORE__LOG__LEVEL", "PATH"]


@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("https://ghp_0123456789abcdefghij@example.org/x", "ghp_0123456789abcdefghij"),
        ("https://hooks.example/x?token=abc123&page=2", "abc123"),
        ("https://hooks.example/x?page=2&api_key=abc123", "abc123"),
        ("postgres://app:hunter2@db/app", "hunter2"),
    ],
)
def test_a_url_does_not_show_its_secret(text: str, hidden: str) -> None:
    assert hidden not in mask_url_credentials(text)


def test_an_ordinary_url_stays_as_it_is() -> None:
    for text in ("ssh://git@example.org/a.git", "https://example.org/?page=2&keyword=a", "a@b.c"):
        assert mask_url_credentials(text) == text


def test_more_names_are_secret() -> None:
    for key in ("db.pwd", "mail.smtp_pass", "hooks.hmac_key", "x.jwt", "x.passwords", "x.secrets"):
        assert is_secret_key(key), key
    for key in ("model.max_tokens", "tests.passed", "core.log.level"):
        assert not is_secret_key(key), key


def test_a_folder_name_adds_no_setting_to_a_unit() -> None:
    options = UnitOptions()
    root = Path("/srv/a\nExecStartPre=/bin/evil")
    with pytest.raises(ValueError, match="control character"):
        unit_text("a", ["/usr/bin/python3", "--home", str(root)], root, options)
    text = unit_text("a", ["/opt/$x/python", "--home", "/srv/$HOME"], Path("/srv"), options)
    assert 'ExecStart="/opt/$x/python" "--home" "/srv/$$HOME"' in text


@posix
def test_undo_brings_back_modes_and_links(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    for name, mode in (("key", 0o600), ("run.sh", 0o755), ("page", 0o644)):
        (root / name).write_text(name, encoding="utf-8")
        (root / name).chmod(mode)
    (root / "link").symlink_to("page")
    journal = tmp_path / "txn"
    manager = TransactionManager(root, journal)
    ops = [TxnOp("key", "delete"), TxnOp("run.sh", "delete"), TxnOp.write("link", "new")]
    receipt = manager.run(ops, label="test")
    assert not (root / "link").is_symlink()
    for file in journal.rglob("*.backup/*"):
        assert file.stat().st_mode & 0o777 == 0o600
    manager.undo(receipt.txn_id)
    assert (root / "key").stat().st_mode & 0o777 == 0o600
    assert (root / "run.sh").stat().st_mode & 0o777 == 0o755
    assert os.readlink(root / "link") == "page" and (root / "page").read_text() == "page"


def test_age_names_sizes_and_endings(tmp_path: Path) -> None:
    secret = new_identity()
    long = tmp_path / ("n" * 240)
    long.write_bytes(b"x" * CHUNK)
    sealed = tmp_path / (long.name + ".age")
    encrypt_file(long, sealed, recipient_text(secret))
    decrypt_file(sealed, tmp_path / "back", secret)
    assert (tmp_path / "back").read_bytes() == long.read_bytes()
    garbled = tmp_path / "garbled.age"
    garbled.write_bytes(b"age-encryption.org/v1\n-> X25519 \xff\xfe\n---\n")
    with pytest.raises(AgeError):
        decrypt_file(garbled, tmp_path / "no", secret)
    assert not [path for path in tmp_path.iterdir() if path.name.endswith(".tmp")]
