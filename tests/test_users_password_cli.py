"""'kdx users passwd' and 'kdx users add --password': from a prompt or from stdin."""

from __future__ import annotations

import getpass
import io
import json
import sys
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.constants import ExitCode
from kdx_core.kernel.user_passwords import check_password
from kdx_core.kernel.users import UserStore
from kdx_core.paths import AppPaths

from .test_ipc import base_args

GOOD = "correct horse battery"


def _stored(project_root: Path, args: list[str]) -> UserStore:
    paths = AppPaths.discover(root=args[1], environ={})
    return UserStore(Path(paths.durable_dir) / "users.json")


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def _feed(monkeypatch: pytest.MonkeyPatch, *answers: str) -> list[str]:
    asked: list[str] = []
    queue = list(answers)

    def fake(prompt: str = "") -> str:
        asked.append(prompt)
        return queue.pop(0)

    monkeypatch.setattr(getpass, "getpass", fake)
    monkeypatch.setattr(sys, "stdin", _Tty())
    return asked


def test_passwd_from_stdin_sets_a_verifying_hash(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    assert main([*args, "users", "add", "jana", "--role", "viewer", "--json"]) == 0
    capsys.readouterr()
    monkeypatch.setattr(sys, "stdin", io.StringIO(GOOD + "\n"))
    assert main([*args, "users", "passwd", "jana", "--password-stdin"]) == 0
    out = capsys.readouterr().out
    assert "password of jana set; their other sessions ended" in out and GOOD not in out
    assert check_password(_stored(project_root, args), "jana", GOOD) is not None


def test_passwd_prompts_twice_and_keeps_inner_spaces(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    assert main([*args, "users", "add", "jana"]) == 0
    asked = _feed(monkeypatch, GOOD, GOOD)
    assert main([*args, "users", "passwd", "jana"]) == 0
    assert len(asked) == 2
    assert check_password(_stored(project_root, args), "jana", GOOD) is not None
    capsys.readouterr()


def test_mismatched_prompts_exit_non_zero_and_change_nothing(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    assert main([*args, "users", "add", "jana"]) == 0
    _feed(monkeypatch, GOOD, GOOD + "x")
    assert main([*args, "users", "passwd", "jana"]) == int(ExitCode.ERROR)
    assert "the two passwords differ" in capsys.readouterr().out
    assert not _stored(project_root, args).get("jana").password_hash


def test_a_short_password_is_refused_naming_the_limit(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    assert main([*args, "users", "add", "jana"]) == 0
    capsys.readouterr()
    monkeypatch.setattr(sys, "stdin", io.StringIO("1234567\n"))
    assert main([*args, "users", "passwd", "jana", "--password-stdin"]) == int(ExitCode.ERROR)
    assert "at least 8" in capsys.readouterr().out


def test_passwd_for_an_unknown_user_fails(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(GOOD + "\n"))
    code = main([*base_args(project_root), "users", "passwd", "nobody", "--password-stdin"])
    assert code == int(ExitCode.ERROR)
    assert "nobody" in capsys.readouterr().out


def test_an_empty_stdin_is_refused(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    assert main([*args, "users", "add", "jana"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main([*args, "users", "passwd", "jana", "--password-stdin"]) == int(ExitCode.ERROR)
    assert "no password" in capsys.readouterr().out


def test_add_with_password_asks_twice_and_still_shows_the_token(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    asked = _feed(monkeypatch, GOOD, GOOD)
    assert main([*args, "users", "add", "jana", "--password", "--json"]) == 0
    assert len(asked) == 2
    assert len(json.loads(capsys.readouterr().out)["token"]) > 30
    assert check_password(_stored(project_root, args), "jana", GOOD) is not None


def test_add_with_password_from_stdin_and_a_mismatch_creates_nobody(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    monkeypatch.setattr(sys, "stdin", io.StringIO(GOOD + "\n"))
    assert main([*args, "users", "add", "ana", "--password-stdin"]) == 0
    capsys.readouterr()
    assert check_password(_stored(project_root, args), "ana", GOOD) is not None
    _feed(monkeypatch, GOOD, "other password")
    assert main([*args, "users", "add", "eva", "--password"]) == int(ExitCode.ERROR)
    assert _stored(project_root, args).get("eva") is None


def test_prompts_need_a_terminal(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    assert main([*args, "users", "add", "jana"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert main([*args, "users", "passwd", "jana"]) == int(ExitCode.ERROR)
    assert "no terminal; use --password-stdin" in capsys.readouterr().out


def test_passwd_for_the_owner_says_the_shared_token_has_no_password(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(GOOD + "\n"))
    code = main([*base_args(project_root), "users", "passwd", "owner", "--password-stdin"])
    assert code == int(ExitCode.ERROR)
    assert "the shared token has no password; create a user" in capsys.readouterr().out


def test_add_checks_the_name_before_it_prompts(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = base_args(project_root)
    assert main([*args, "users", "add", "jana"]) == 0
    asked = _feed(monkeypatch, GOOD, GOOD)
    assert main([*args, "users", "add", "jana", "--password"]) == int(ExitCode.ERROR)
    assert main([*args, "users", "add", "Bad Name", "--password"]) == int(ExitCode.ERROR)
    assert asked == []
    capsys.readouterr()
