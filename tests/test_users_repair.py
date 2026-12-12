"""'kdx users repair': rescue a damaged users.json without ever losing a readable record.

It shows which records it keeps and which it cannot read, asks (or takes --yes), keeps the
original as 'users.json.bad-<UTC time>' and writes the kept records in its place in one step.
An undamaged file is left exactly as it is.
"""

from __future__ import annotations

import io
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

from korodexios_core.cli import users_repair
from korodexios_core.cli.entry import main
from korodexios_core.kernel.user_names import UserError, UsersDamaged
from korodexios_core.kernel.user_passwords import check_password, has_admin, set_password
from korodexios_core.kernel.users import UserStore
from korodexios_core.paths import AppPaths

from .test_ipc import base_args

GOOD = "correct horse battery"
BACKUP = re.compile(r"^users\.json\.bad-\d{8}T\d{6}Z(-\d+)?$")


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def _path(project_root: Path) -> Path:
    paths = AppPaths.discover(root=str(project_root), environ={})
    return Path(paths.durable_dir) / "users.json"


def _damaged(project_root: Path) -> tuple[Path, dict[str, Any]]:
    """bob (viewer, with a password) and ann (admin) readable; four records that are not."""
    path = _path(project_root)
    store = UserStore(path)
    store.add("bob", "viewer")
    set_password(store, "bob", GOOD)
    store.add("ann", "admin")
    document = json.loads(path.read_text(encoding="utf-8"))
    readable = {item["name"]: dict(item) for item in document["users"]}
    document["users"] += [
        dict(readable["ann"], role="viewer"),  # ann listed twice: the first record counts
        {"name": "cid", "role": "Admin", "token_sha256": "ab" * 32},  # not a role
        {"name": "dan", "role": "viewer"},  # no token_sha256
        "not a record",
    ]
    path.write_text(json.dumps(document), encoding="utf-8")
    return path, readable


def _backups(path: Path) -> list[Path]:
    return sorted(p for p in path.parent.iterdir() if p.name.startswith("users.json.bad-"))


def test_an_undamaged_file_is_left_untouched(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _path(project_root)
    store = UserStore(path)
    store.add("bob", "viewer")
    before, stamp = path.read_bytes(), path.stat().st_mtime_ns
    assert main([*base_args(project_root), "users", "repair", "--yes"]) == 0
    assert "nothing to repair" in capsys.readouterr().out
    assert path.read_bytes() == before and path.stat().st_mtime_ns == stamp
    assert _backups(path) == []


def test_no_users_file_means_nothing_to_repair(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*base_args(project_root), "users", "repair"]) == 0
    assert "nothing to repair" in capsys.readouterr().out
    assert not _path(project_root).exists()


def test_yes_keeps_every_readable_record_and_moves_the_original_aside(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, readable = _damaged(project_root)
    original = path.read_bytes()
    assert main([*base_args(project_root), "users", "repair", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "records kept: 2" in out and "bob" in out and "ann" in out
    assert "unreadable records: 4" in out
    for word in ("listed twice", "'Admin'", "token_sha256", "not a record"):
        assert word in out, word
    hashes = [str(v) for item in readable.values() for v in item.values() if len(str(v)) > 20]
    assert hashes and not [h for h in hashes if h in out], "no hash is shown"
    [backup] = _backups(path)
    assert BACKUP.match(backup.name), backup.name
    assert backup.read_bytes() == original, "the original is kept byte for byte"
    if os.name == "posix":
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    written = json.loads(path.read_text(encoding="utf-8"))
    assert {item["name"]: item for item in written["users"]} == readable
    store = UserStore(path)
    assert [u.name for u in store.users()] == ["ann", "bob"] and store.skipped == 0
    assert check_password(store, "bob", GOOD) is not None and has_admin(store)
    store.add("eve", "viewer")  # writes work again


def test_without_yes_and_without_a_terminal_nothing_is_written(
    project_root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path, _ = _damaged(project_root)
    original = path.read_bytes()
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main([*base_args(project_root), "users", "repair"]) == 1
    out = capsys.readouterr().out
    assert "--yes" in out and "records kept: 2" in out
    assert path.read_bytes() == original and _backups(path) == []


@pytest.mark.parametrize(("answer", "written"), [("n\n", False), ("\n", False), ("y\n", True)])
def test_the_person_is_asked_and_the_default_is_no(
    project_root: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    answer: str,
    written: bool,
) -> None:
    path, _ = _damaged(project_root)
    original = path.read_bytes()
    monkeypatch.setattr(sys, "stdin", _Tty(answer))
    assert main([*base_args(project_root), "users", "repair"]) == 0
    out = capsys.readouterr().out
    assert "[y/N]" in out
    if written:
        assert len(_backups(path)) == 1 and UserStore(path).skipped == 0
    else:
        assert "nothing was changed" in out
        assert path.read_bytes() == original and _backups(path) == []


def test_a_file_changed_while_asking_is_not_written(
    project_root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path, _ = _damaged(project_root)
    changed = path.read_bytes() + b" "

    def meanwhile(request: Any, question: str) -> bool:
        path.write_bytes(changed)  # another terminal edits the file while we wait
        return True

    monkeypatch.setattr(users_repair, "_agreed", meanwhile)
    assert main([*base_args(project_root), "users", "repair"]) == 1
    assert "changed" in capsys.readouterr().out
    assert path.read_bytes() == changed and _backups(path) == []


@pytest.mark.parametrize(
    "content",
    [b'{"users": [ {"name": "ann", ', b"", b'{"schema": 1, "users": ["x", 7]}', b"\xff\xfe"],
    ids=["truncated", "empty", "no-record-readable", "not-text"],
)
def test_a_file_with_nothing_readable_is_never_written_even_with_yes(
    project_root: Path, capsys: pytest.CaptureFixture[str], content: bytes
) -> None:
    path = _path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    assert main([*base_args(project_root), "users", "repair", "--yes"]) == 1
    out = capsys.readouterr().out
    assert "nothing was written" in out and "kdx users add NAME --role admin" in out
    assert path.read_bytes() == content, "the original stays exactly as it was"
    assert _backups(path) == []


def test_apply_refuses_a_plan_that_keeps_nothing(project_root: Path) -> None:
    path = _path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"[")
    store = UserStore(path)
    plan = users_repair.plan_repair(b"[")
    with pytest.raises(UserError):
        users_repair.apply_repair(store, plan, 0.0)
    assert path.read_bytes() == b"[" and _backups(path) == []


def test_a_value_that_is_not_valid_is_named_as_such(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _damaged(project_root)
    assert main([*base_args(project_root), "users", "repair", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "'cid': a value is not valid (" in out, out


@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
def test_a_backup_never_overwrites_an_earlier_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    path = tmp_path / "users.json"
    first = users_repair.backup_path(path, 1_800_000_000.0)
    first.write_text("earlier", encoding="utf-8")
    second = users_repair.backup_path(path, 1_800_000_000.0)
    assert first.name == "users.json.bad-20270115T080000Z"
    assert second.name == "users.json.bad-20270115T080000Z-2"
    assert first.read_text(encoding="utf-8") == "earlier"
    assert not set(second.name) & set('<>:"/\\|?*'), "a name Windows accepts too"


def test_the_damaged_file_message_names_the_repair_command(project_root: Path) -> None:
    path, _ = _damaged(project_root)
    with pytest.raises(UsersDamaged, match="kdx users repair"):
        UserStore(path).add("eve", "viewer")
