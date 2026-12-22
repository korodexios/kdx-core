"""Two ways into the local settings: 'kdx locale set' beside 'config set', and odd YAML values."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

import pytest
import yaml

from kdx_core import yamlio
from kdx_core.cli.entry import main
from kdx_core.config.url_secrets import mask_url_credentials
from kdx_core.kernel.audit import mask_command
from kdx_core.kernel.database import Database
from kdx_core.kernel.limiter_state import read_limiter_states
from kdx_core.kernel.typed_secrets import declare_command, masked_message
from kdx_core.paths import AppPaths
from kdx_core.security.sealing import editing


def kdx(root: Path, *args: str) -> int:
    return main(["--home", str(root), "--no-log-file", "--no-color", *args])


def test_locale_set_waits_for_another_change(project_root: Path) -> None:
    local = project_root / "kdx.local.yml"
    codes: list[int] = []
    setting = threading.Thread(
        target=lambda: codes.append(kdx(project_root, "locale", "set", "sk"))
    )
    with editing(AppPaths.discover(project_root)):
        setting.start()
        setting.join(1.5)
        assert setting.is_alive() and not local.exists()
        local.write_text("core: {cli: {width: 123}}\n", encoding="utf-8")
    setting.join(20)
    assert codes == [0]
    saved = yaml.safe_load(local.read_text(encoding="utf-8"))
    assert saved == {"core": {"cli": {"width": 123}, "locale": "sk"}}


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root opens all")
def test_a_lock_of_another_account_is_named(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert kdx(project_root, "config", "set", "core.cli.width", "90") == 0
    lock = project_root / "var" / "locks" / "config-edit.lock"
    lock.chmod(0)
    try:
        assert kdx(project_root, "config", "set", "core.cli.width", "91") != 0
    finally:
        lock.chmod(0o600)
    said = "".join(capsys.readouterr())
    assert "config-edit.lock cannot be opened" in said and "unexpected" not in said


def test_a_huge_number_in_a_limiter_file_is_dropped(tmp_path: Path) -> None:
    (tmp_path / "api.json").write_text('{"used": ' + "9" * 400 + ', "calls": 2}', encoding="utf-8")
    assert read_limiter_states(tmp_path)[0]["calls"] == 2


def test_wrong_sql_from_a_module_stays_an_sqlite_error(tmp_path: Path) -> None:
    db = Database(tmp_path / "a.sqlite3")
    db.migrate([(1, "CREATE TABLE t (id)")])
    with pytest.raises(sqlite3.Error):
        db.query("SELECT ?")
    with pytest.raises(sqlite3.IntegrityError), db.transaction():
        raise sqlite3.IntegrityError("the module's own")


def test_masking_a_long_text_takes_no_longer_than_reading_it() -> None:
    """A viewer's refused command is masked for the audit log: it must not stop the daemon."""
    declare_command(("users", "add"), ["--password"])
    for text in (
        "no" + " a" * 300_000,
        "://" + "a." * 100_000,
        "a://b:" * 50_000 + "@",
        "a://b:" * 50_000,
    ):
        started = time.monotonic()
        mask_command(text, failed=True)
        assert time.monotonic() - started < 2.0


def test_a_message_with_many_secrets_is_answered_at_once() -> None:
    tokens = [word for _ in range(20_000) for word in ("--token", "val")]
    started = time.monotonic()
    assert "val" not in masked_message("unknown: " + " ".join(tokens), tokens)
    other = [word for number in range(20_000) for word in ("--token", f"val{number}")]
    assert "val" not in masked_message("unknown: " + " ".join(other), other).split()
    assert time.monotonic() - started < 2.0


@pytest.mark.parametrize("text", ["a: !!bool x", "a: !!int ''", "a: !!timestamp x"])
def test_a_wrong_yaml_tag_is_a_yaml_error(text: str) -> None:
    with pytest.raises(yaml.YAMLError):
        yamlio.safe_load(text)


def test_a_date_that_does_not_exist_is_a_configuration_error(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(yaml.YAMLError):
        yamlio.safe_load("day: 2024-13-45")
    (project_root / "kdx.yml").write_text("app: {day: 2024-13-45}\n", encoding="utf-8")
    assert kdx(project_root, "status") == 3
    assert "unexpected" not in "".join(capsys.readouterr())


@pytest.mark.parametrize(
    ("url", "shown"),
    [
        ("postgres://app:hun/ter@db/app", "postgres://app:#@db/app"),
        ("postgres://app:hun@ter@db/app", "postgres://app:#@db/app"),
        ("see http://127.0.0.1:8080/a@b now", "see http://127.0.0.1:8080/a@b now"),
        ("ssh://git@host/x and mail a@b", "ssh://git@host/x and mail a@b"),
        ("postgres://app:hun'ter@db/x", "postgres://app:#@db/x"),
        ("postgres://app:hun<t/er@db/x", "postgres://app:#@db/x"),
        ("redis://:12#hunter@h/0", "redis://:#@h/0"),
        ("redis://:12/hunter@h/0", "redis://:#@h/0"),
        ('{"u":"http://a:pw@h/x","m":"a@b"}', '{"u":"http://a:#@h/x","m":"a@b"}'),
        ("http://h:80/x,redis://:pw@h", "http://h:80/x,redis://:#@h"),
        ("http://h:8080?token=ab@cd", "http://h:#"),
        ("http://h:8080?a=x@y&token=ab@cd&b=1", "http://h:#&b=1"),
        ("redis://u:12#hunter@h/0", "redis://u:#@h/0"),
    ],
)
def test_a_password_pasted_into_a_url_is_masked_whole(url: str, shown: str) -> None:
    assert mask_url_credentials(url, marker="#") == shown
