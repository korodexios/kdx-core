"""A one-shot command's console shows its answer; the chassis' own lines go to the log file.

Before, every command ('kdx status', even 'kdx init --help') printed 'chassis prepared' and
'chassis stopped' on stderr. They stay in the log file, on the console with -v, and the
daemon ('kdx run') still says when it started and stopped.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.cli.entry import main


def _run(capsys: pytest.CaptureFixture[str], home: Path, *args: str) -> str:
    assert main(["--home", str(home), "--no-color", *args]) == 0
    return capsys.readouterr().err


def test_one_shot_commands_keep_the_console_quiet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "kdx.yml").write_text("name: quiet\n", encoding="utf-8")
    (tmp_path / "var" / "log").mkdir(parents=True)  # a project that has run: its log has a home
    err = _run(capsys, tmp_path, "config", "show")
    assert "chassis prepared" not in err and "chassis stopped" not in err
    log = (tmp_path / "var" / "log" / "kdx.log").read_text(encoding="utf-8")
    assert "chassis prepared" in log and "chassis stopped" in log  # the file keeps them
    assert "chassis prepared" in _run(capsys, tmp_path, "-v", "config", "show")


def test_the_daemon_still_says_when_it_starts_and_stops(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    err = _run(capsys, tmp_path, "run", "--once")
    assert "chassis started" in err and "chassis stopped" in err
