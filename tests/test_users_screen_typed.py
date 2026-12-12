"""M8: 'kdx ui users add|passwd' take no password typed on a command line.

The Users screen sends the password as a named value of the request body; a value typed after
'--password' (in a terminal, or as an argv token over the control plane) would sit in the shell
history and in the job's command line, so it is refused and hidden from help. The terminal twin
is 'kdx users add NAME --password-stdin'.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path

import pytest

from korodexios_core.cli.entry import main
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.cli_contract import CliArgument, add_command_arguments
from korodexios_core.kernel.user_passwords import check_password
from korodexios_core.modules.web_console.describe import describe_argument

from .test_console_token import build
from .test_ipc import base_args
from .test_users_panel import SECRET, _run, _tokens

TYPED = "hunter-typed-2222"


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    yield built
    built.shutdown()


@pytest.mark.parametrize("command", [["add", "bob"], ["passwd", "bob"]])
def test_a_typed_password_is_refused_on_the_terminal(
    project_root: Path, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    args = base_args(project_root)
    if command[0] == "passwd":
        assert main([*args, "users", "add", "bob", "--role", "viewer", "--json"]) == 0
    capsys.readouterr()
    code = main([*args, "ui", "users", *command, "--password", TYPED])
    captured = capsys.readouterr()
    assert code != 0
    assert "--password-stdin" in captured.out + captured.err
    assert TYPED not in captured.out + captured.err
    users = project_root / "data" / "users.json"
    assert not users.exists() or "password_scrypt" not in users.read_text(encoding="utf-8")


@pytest.mark.parametrize("command", ["add", "passwd"])
def test_help_does_not_offer_a_password_value(
    project_root: Path, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    assert main([*base_args(project_root), "ui", "users", command, "--help"]) == 0
    out = capsys.readouterr().out
    assert "NAME" in out and "--password" not in out


@pytest.mark.parametrize("token", [["--password", TYPED], [f"--password={TYPED}"]])
def test_a_password_in_the_argument_list_is_refused_over_the_control_plane(
    chassis: Chassis, token: list[str]
) -> None:
    who = _tokens(chassis)
    status, data, _ = _run(chassis, who["boss"], "ui users add", ["anna", *token])
    assert status >= 400 or data["result"]["exit_code"] != 0, data
    assert chassis.ipc.users.get("anna") is None  # type: ignore[union-attr]
    status, data, _ = _run(chassis, who["boss"], "ui users passwd", ["eve", *token])
    assert check_password(chassis.ipc.users, "eve", TYPED) is None  # type: ignore[arg-type]


def test_the_console_form_still_sets_the_password_in_the_body(chassis: Chassis) -> None:
    who = _tokens(chassis)
    status, data, _ = _run(chassis, who["boss"], "ui users add", ["anna"], password=SECRET)
    assert status == 200 and data["result"]["exit_code"] == 0, data
    status, data, _ = _run(chassis, who["boss"], "ui users passwd", ["eve"], password=SECRET)
    assert status == 200 and data["result"]["exit_code"] == 0, data
    store = chassis.ipc.users
    assert check_password(store, "anna", SECRET) is not None  # type: ignore[arg-type]
    assert check_password(store, "eve", SECRET) is not None  # type: ignore[arg-type]


def test_a_body_only_argument_parses_no_token_and_still_describes_a_secret_field() -> None:
    argument = CliArgument(("--password",), dest="password", action="body_only")
    parser = argparse.ArgumentParser(prog="x", exit_on_error=False, add_help=False)
    add_command_arguments(parser, (argument,))
    with pytest.raises((argparse.ArgumentError, SystemExit)):
        parser.parse_args(["--password", TYPED])
    assert parser.parse_args([]).password is None
    described = describe_argument(argument)
    assert described["secret"] is True and described["kind"] == "str"
