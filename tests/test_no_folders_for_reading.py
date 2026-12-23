"""A command that only reads leaves no folder behind, also where it may not write."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.owner_only import private_parents


def run(root: Path, *argv: str) -> int:
    return main(["--home", str(root), *argv])


def left(root: Path) -> list[str]:
    return sorted(path.name for path in root.iterdir())


READING = [
    ("version",),
    ("--help",),
    ("users", "list"),
    ("conventions",),
    ("config", "show"),
    ("jobs", "--url", "http://127.0.0.1:9", "list"),
]


@pytest.mark.parametrize("argv", READING, ids=lambda argv: argv[0])
def test_a_reading_command_leaves_nothing_behind(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: tuple[str, ...]
) -> None:
    run(tmp_path, *argv)
    assert left(tmp_path) == []


@pytest.mark.posix
@pytest.mark.skipif(getattr(os, "geteuid", lambda: 0)() == 0, reason="root writes everywhere")
def test_a_folder_nobody_may_write_to_is_no_reason_to_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tmp_path.chmod(0o500)
    try:
        for argv in (("version",), ("--help",), ("users", "list")):
            assert run(tmp_path, *argv) == 0
        assert "Traceback" not in capsys.readouterr().err
    finally:
        tmp_path.chmod(0o700)


@pytest.mark.posix
def test_what_a_writing_command_makes_is_for_its_owner_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = os.umask(0o022)
    try:
        assert run(tmp_path, "users", "add", "ann", "--role", "admin") == 0
    finally:
        os.umask(old)
    made = [path for path in (tmp_path / "data", tmp_path / "var") if path.exists()]
    assert tmp_path / "data" in made
    for path in made:
        assert stat.S_IMODE(path.stat().st_mode) == 0o700


@pytest.mark.posix
def test_only_new_parents_are_closed(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    shared.chmod(0o755)
    private_parents(shared / "a" / "b")
    modes = [stat.S_IMODE((shared / part).stat().st_mode) for part in ("", "a", "a/b")]
    assert modes == [0o755, 0o700, 0o700]


def test_a_module_command_still_has_its_folders(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(tmp_path, "heartbeat", "status") == 0
    assert (tmp_path / "var").is_dir()


def test_the_log_starts_with_what_is_worth_a_folder(tmp_path: Path) -> None:
    import logging

    from kdx_core.logging.rotating import ReopeningRotatingFileHandler

    path = tmp_path / "var" / "log" / "kdx.log"
    handler = ReopeningRotatingFileHandler(path, encoding="utf-8", delay=True)
    try:
        for level, there in ((logging.INFO, False), (logging.WARNING, True), (logging.INFO, True)):
            handler.handle(logging.LogRecord("x", level, "f", 1, f"line {level}", (), None))
            assert path.exists() is there
    finally:
        handler.close()
    assert path.read_text().split() == ["line", "30", "line", "20"]
