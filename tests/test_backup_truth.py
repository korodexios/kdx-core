"""A backup copy holds what it says, says what it lacks, and never replaces a better one."""

from __future__ import annotations

import json
import os
import signal
import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.modules.backup_engine.engine import (
    BackupResult,
    BackupSettings,
    build_plan,
    default_stamp,
    execute_plan,
)
from kdx_core.modules.backup_engine.marker import INCOMPLETE_MARKER, SEALED_MARKER, is_incomplete
from kdx_core.modules.backup_engine.restore import RestoreError, restore_tree
from kdx_core.modules.backup_engine.retention import prune_copies
from kdx_core.security.age import encrypt_file, new_identity, recipient_text

posix = pytest.mark.skipif(os.name == "nt", reason="POSIX files")
unprivileged = pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads every file"
)
SECRET = new_identity()


def copy_of(source: Path, dest: Path, **more: Any) -> BackupResult:
    return execute_plan(build_plan(BackupSettings(source=source, dest=dest, **more)))


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    source = tmp_path / "project"
    source.mkdir()
    (source / "kdx.yml").write_text("{}\n", encoding="utf-8")
    return source


@pytest.fixture
def busy(tree: Path) -> Iterator[Path]:
    """A database whose rows always sum to 0, and a writer that never stops moving amounts."""
    path = tree / "ledger.sqlite3"
    first = sqlite3.connect(path)
    first.execute("PRAGMA journal_mode=WAL")
    first.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, amount INTEGER, pad TEXT)")
    first.execute("CREATE INDEX by_amount ON t (amount, pad)")
    first.executemany("INSERT INTO t (amount, pad) VALUES (0, ?)", [("x" * 400,)] * 4000)
    first.commit()
    stop = threading.Event()

    def write() -> None:
        link = sqlite3.connect(path, timeout=10)
        number = 0
        while not stop.is_set():
            number += 1
            low = number * 7 % 3999 + 1
            link.execute("UPDATE t SET amount = amount + ? WHERE id = ?", (number, low))
            link.execute("UPDATE t SET amount = amount - ? WHERE id = ?", (number, low + 1))
            link.commit()
        link.close()

    writer = threading.Thread(target=write)
    writer.start()
    yield path
    stop.set()
    writer.join()
    first.close()


def sound(path: Path) -> bool:
    with sqlite3.connect(path) as link:
        whole = link.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        return bool(
            whole and link.execute("SELECT sum(amount), count(*) FROM t").fetchone() == (0, 4000)
        )


@pytest.mark.parametrize("recipient", ["", recipient_text(SECRET)])
def test_a_database_in_use_is_copied_as_one_moment(
    busy: Path, tree: Path, tmp_path: Path, recipient: str
) -> None:
    for number in range(4):
        result = copy_of(tree, tmp_path / "dest", recipient=recipient)
        assert result.complete, result.errors
        names = {path.name for path in result.plan.target.iterdir()}
        assert not [
            name for name in names if "-wal" in name or "-shm" in name or "snapshot" in name
        ]
        target = tmp_path / f"restored-{number}"
        restore_tree(result.plan.target, target, SECRET if recipient else None)
        assert sound(target / "ledger.sqlite3")
    assert not list(tree.glob(".kdx-*"))


def test_rows_only_in_the_write_ahead_log_are_in_the_copy(tree: Path, tmp_path: Path) -> None:
    link = sqlite3.connect(tree / "a.db")
    link.execute("PRAGMA journal_mode=WAL")
    link.execute("CREATE TABLE t (x)")
    link.execute("INSERT INTO t VALUES (7)")
    link.commit()
    result = copy_of(tree, tmp_path / "dest")
    assert [name.name for name in result.plan.files] == ["a.db", "kdx.yml"]
    copied = sqlite3.connect(result.plan.target / "a.db")
    assert copied.execute("SELECT x FROM t").fetchall() == [(7,)]
    copied.close()
    link.close()


def test_a_file_that_only_looks_like_a_database_is_copied(tree: Path, tmp_path: Path) -> None:
    (tree / "odd.db").write_bytes(b"SQLite format 3\x00 and then nothing of the kind")
    result = copy_of(tree, tmp_path / "dest")
    assert result.complete
    assert (result.plan.target / "odd.db").read_bytes() == (tree / "odd.db").read_bytes()


@posix
@pytest.mark.parametrize("recipient", ["", recipient_text(SECRET)])
def test_a_pipe_is_skipped_not_waited_for(tree: Path, tmp_path: Path, recipient: str) -> None:
    os.mkfifo(tree / "pipe")

    def stuck(_signal: int, _frame: object) -> None:
        raise TimeoutError("the backup waits for the pipe")

    before = signal.signal(signal.SIGALRM, stuck)
    signal.alarm(10)
    try:
        result = copy_of(tree, tmp_path / "dest", recipient=recipient)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, before)
    assert result.complete and result.copied == 1
    assert result.plan.skipped == ["pipe (not a regular file)"]


@posix
@pytest.mark.parametrize("recipient", ["", recipient_text(SECRET)])
def test_modes_and_times_survive_a_round_trip(tree: Path, tmp_path: Path, recipient: str) -> None:
    for name, mode in (("run.sh", 0o755), ("key", 0o600), ("page", 0o644)):
        (tree / name).write_text(name, encoding="utf-8")
        os.chmod(tree / name, mode)
        os.utime(tree / name, (1_700_000_000, 1_700_000_000))
    result = copy_of(tree, tmp_path / "dest", recipient=recipient)
    back = tmp_path / "back"
    restore_tree(result.plan.target, back, SECRET if recipient else None)
    for name, mode in (("run.sh", 0o755), ("key", 0o600), ("page", 0o644)):
        status = (back / name).stat()
        assert (status.st_mode & 0o777, int(status.st_mtime)) == (mode, 1_700_000_000), name


def test_the_projects_own_age_file_comes_back_as_it_was(tree: Path, tmp_path: Path) -> None:
    encrypt_file(tree / "kdx.yml", tree / "own.age", recipient_text(new_identity()))
    for recipient in ("", recipient_text(SECRET)):
        result = copy_of(tree, tmp_path / "dest", recipient=recipient)
        assert (result.plan.target / SEALED_MARKER).is_file() is bool(recipient)
        back = tmp_path / f"back{bool(recipient)}"
        assert restore_tree(result.plan.target, back, SECRET if recipient else None) == 2
        assert (back / "own.age").read_bytes() == (tree / "own.age").read_bytes()
        assert sorted(path.name for path in back.iterdir()) == ["kdx.yml", "own.age"]


def test_an_encrypted_copy_without_a_note_still_opens(tree: Path, tmp_path: Path) -> None:
    result = copy_of(tree, tmp_path / "dest", recipient=recipient_text(SECRET))
    (result.plan.target / SEALED_MARKER).unlink()  # as copies made before the note existed
    with pytest.raises(RestoreError, match="encrypted"):
        restore_tree(result.plan.target, tmp_path / "no", None)
    assert restore_tree(result.plan.target, tmp_path / "yes", SECRET) == 1
    assert (tmp_path / "yes" / "kdx.yml").is_file()


def test_a_plain_copy_of_age_files_only_comes_back(tree: Path, tmp_path: Path) -> None:
    encrypt_file(tree / "kdx.yml", tree / "own.age", recipient_text(new_identity()))
    (tree / "kdx.yml").unlink()
    result = copy_of(tree, tmp_path / "dest")
    assert restore_tree(result.plan.target, tmp_path / "back", None) == 1
    assert [path.name for path in (tmp_path / "back").iterdir()] == ["own.age"]


def idle_database(folder: Path) -> Path:
    folder.mkdir()
    link = sqlite3.connect(folder / "a.db")
    link.execute("PRAGMA journal_mode=WAL")
    link.execute("CREATE TABLE t (id)")
    link.commit()
    link.close()
    return folder / "a.db"


@pytest.mark.parametrize("recipient", ["", recipient_text(SECRET)])
def test_a_backup_leaves_nothing_beside_an_idle_database(
    tree: Path, tmp_path: Path, recipient: str
) -> None:
    path = idle_database(tree / "data")
    before = path.read_bytes()
    assert copy_of(tree, tmp_path / "dest", recipient=recipient).errors == []
    assert [item.name for item in path.parent.iterdir()] == ["a.db"]
    assert path.read_bytes() == before


@posix
@unprivileged
@pytest.mark.parametrize("recipient", ["", recipient_text(SECRET)])
def test_a_database_in_a_folder_only_read_is_copied(
    tree: Path, tmp_path: Path, recipient: str
) -> None:
    folder = tree / "readonly"
    folder.mkdir()
    link = sqlite3.connect(folder / "a.db")
    link.execute("CREATE TABLE t (id)")
    link.commit()
    link.close()
    folder.chmod(0o555)
    scratch = tmp_path / "scratch"
    try:
        result = copy_of(tree, tmp_path / "dest", recipient=recipient, scratch=scratch)
    finally:
        folder.chmod(0o755)
    assert result.errors == [] and not (scratch.is_dir() and list(scratch.iterdir()))
    restore_tree(result.plan.target, tmp_path / "back", SECRET if recipient else None)
    assert sound_schema(tmp_path / "back" / "readonly" / "a.db") == ["t"]


def sound_schema(path: Path) -> list[str]:
    link = sqlite3.connect(path)
    try:
        return [name for (name,) in link.execute("SELECT name FROM sqlite_master")]
    finally:
        link.close()


def test_a_restore_into_the_copy_or_a_file_is_refused(tree: Path, tmp_path: Path) -> None:
    result = copy_of(tree, tmp_path / "dest")
    for target in (result.plan.target / "here", tree / "kdx.yml"):
        with pytest.raises(RestoreError):
            restore_tree(result.plan.target, target, None)


def aged(dest: Path, days: float, *, complete: bool = True) -> Path:
    folder = dest / default_stamp(time.time() - days * 86_400)
    folder.mkdir(parents=True)
    if not complete:
        (folder / INCOMPLETE_MARKER).write_text("{}", encoding="utf-8")
    return folder


def test_retention_never_removes_the_newest_good_copy(tmp_path: Path) -> None:
    older, good, broken = aged(tmp_path, 30), aged(tmp_path, 20), aged(tmp_path, 10, complete=False)
    recent = aged(tmp_path, 1, complete=False)
    report = prune_copies(tmp_path, 7, logger=None)
    assert report.removed == 2
    assert good.is_dir() and recent.is_dir() and not older.exists() and not broken.exists()


def test_a_failed_run_ages_out_only_unfinished_copies(tmp_path: Path) -> None:
    older, good, broken = aged(tmp_path, 30), aged(tmp_path, 20), aged(tmp_path, 10, complete=False)
    now = aged(tmp_path, 9, complete=False)
    assert prune_copies(tmp_path, 7, keep=now, short=True, logger=None).removed == 1
    assert older.is_dir() and good.is_dir() and now.is_dir() and not broken.exists()


def test_without_a_finished_copy_the_fullest_one_stays(tmp_path: Path) -> None:
    oldest, full, small = (aged(tmp_path, days, complete=False) for days in (30, 20, 10))
    (full / "data.bin").write_bytes(b"x" * 10_000)
    made = aged(tmp_path, 0, complete=False)
    assert prune_copies(tmp_path, 7, keep=made, short=True, logger=None).removed == 2
    assert full.is_dir() and made.is_dir() and not oldest.exists() and not small.exists()


def test_force_overrules_the_limit_and_nothing_else(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--home", str(project_root), "--no-log-file", "--no-color", "backup", "run", "--force"]
    for wrong in (["--source", str(project_root / "missing")], ["--max-size", "much"]):
        assert main([*args, *wrong]) == 1
        said = "".join(capsys.readouterr())
        assert "unexpected" not in said and "--force" not in said
    assert main([*args, "--max-size", "1"]) == 0


@posix
@unprivileged
@pytest.mark.parametrize("closed", ["file", "folder"])
def test_a_short_copy_fails_and_replaces_nothing(
    project_root: Path, capsys: pytest.CaptureFixture[str], closed: str
) -> None:
    config = "modules:\n  backup_engine: {auto_prune_days: 7}\n"
    (project_root / "kdx.yml").write_text(config, encoding="utf-8")
    good = aged(project_root / "var" / "lib" / "backups", 21)
    locked = project_root / "content" / "locked"
    locked.parent.mkdir()
    if closed == "file":
        locked.write_text("x", encoding="utf-8")
    else:
        locked.mkdir()
    locked.chmod(0)
    args = ["--home", str(project_root), "--no-log-file", "--no-color", "backup", "run"]
    try:
        assert main(args) == 1
        text = capsys.readouterr()
        assert "incomplete" in text.out + text.err and "[✓]" not in text.out
        assert main([*args, "--json"]) == 1
        out = capsys.readouterr().out
        report = json.loads(out[out.index("{") : out.rindex("}") + 1])
        assert "content/locked" in report["errors"][0]
        assert is_incomplete(Path(report["target"])) and good.is_dir()
    finally:
        locked.chmod(0o700)
    assert main(args) == 0
    assert not good.exists()  # now there is a newer good one


def test_excluding_more_keeps_the_usual_excludes(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("var/chassis.ipc", "var/tls/key.pem", "var/chassis.lock", "skip.txt"):
        (project_root / name).parent.mkdir(parents=True, exist_ok=True)
        (project_root / name).write_text("x", encoding="utf-8")
    args = ["--home", str(project_root), "--no-log-file", "backup", "run", "--json"]
    for more in (["--exclude", "skip.txt"], ["--source", str(project_root / "var")]):
        assert main([*args, *more]) == 0
        out = capsys.readouterr().out
        target = Path(json.loads(out[out.index("{") : out.rindex("}") + 1])["target"])
        names = {path.name for path in target.rglob("*")}
        assert not names & {"chassis.ipc", "key.pem", "skip.txt"}, more
        assert not names & {"backup_engine.lock", "chassis.lock"}, more


@posix
def test_a_link_does_not_carry_the_session_key(tree: Path, tmp_path: Path) -> None:
    (tree / "data").mkdir()
    (tree / "data" / "session.key").write_text("k", encoding="utf-8")
    (tree / "innocent").symlink_to(tree / "data" / "session.key")
    plan = build_plan(
        BackupSettings(
            source=tree,
            dest=tmp_path / "dest",
            follow_symlinks=True,
            withheld=(tree / "data" / "session.key",),
        )
    )
    assert [path.name for path in plan.files] == ["kdx.yml"]


@posix
def test_reset_leaves_a_linked_folder_of_backups(project_root: Path, tmp_path: Path) -> None:
    disk = tmp_path / "disk"
    disk.mkdir()
    place = project_root / "var" / "lib" / "backups"
    place.parent.mkdir(parents=True, exist_ok=True)
    place.symlink_to(disk, target_is_directory=True)
    junk = place.with_name("junk")
    junk.symlink_to(disk, target_is_directory=True)
    assert main(["--home", str(project_root), "--no-log-file", "reset", "--apply"]) == 0
    assert place.is_symlink() and not junk.is_symlink()


def test_reset_leaves_the_backups(project_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--home", str(project_root), "--no-log-file"]
    assert main([*args, "backup", "run"]) == 0
    junk = project_root / "var" / "lib" / "cache" / "x"
    junk.parent.mkdir(parents=True)
    junk.write_text("x", encoding="utf-8")
    assert main([*args, "reset", "--apply"]) == 0
    assert not junk.exists() and not junk.parent.exists()
    copies = list((project_root / "var" / "lib" / "backups").iterdir())
    assert len(copies) == 1 and (copies[0] / "kdx.yml").is_file()
    assert "backups" in capsys.readouterr().out
