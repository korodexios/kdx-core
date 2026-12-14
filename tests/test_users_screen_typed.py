"""M8: 'kdx ui users add|passwd' take no password typed on a command line.

The Users screen sends the password as a named value of the request body; a value typed after
'--password' (in a terminal, or as an argv token over the control plane) would sit in the shell
history and in the job's command line, so it is refused and hidden from help. The terminal twin
is 'kdx users add NAME --password-stdin'.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from korodexios_core.cli.entry import main
from korodexios_core.constants import REDACTION
from korodexios_core.kernel.audit import AUDIT_FILE_NAME, read_audit
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.cli_contract import CliArgument, add_command_arguments
from korodexios_core.kernel.typed_secrets import (
    Strict,
    declare_command,
    hide_undeclared,
    known_flags,
)
from korodexios_core.kernel.user_passwords import check_password
from korodexios_core.modules.web_console.describe import describe_argument

from .test_console_token import build, call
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


# -- a mistyped or shortened secret flag is not echoed back or written to the audit log


@pytest.mark.parametrize(
    "token",
    [
        ["--pass", TYPED],
        [f"--pass={TYPED}"],
        ["--passw", TYPED],
        [f"--p={TYPED}"],
        ["--password-typo", TYPED],
    ],
)
def test_a_value_after_a_shortened_secret_flag_is_hidden_in_the_answer_and_the_audit(
    chassis: Chassis, token: list[str]
) -> None:
    who = _tokens(chassis)
    status, data, _ = _run(chassis, who["boss"], "ui users add", ["anna", *token])
    assert status >= 400 and "did not parse" in data["error"], data
    assert TYPED not in json.dumps(data), data
    audit = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    lines = [e for e in read_audit(audit, limit=1000) if e.get("action") == "rpc"]
    assert lines and TYPED not in json.dumps(lines), lines


def test_a_parse_error_still_names_the_harmless_tokens(chassis: Chassis) -> None:
    who = _tokens(chassis)
    status, data, _ = _run(chassis, who["boss"], "ui manifest", ["--colour", "blue"])
    assert status >= 400 and "--colour blue" in data["error"], data
    audit = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    assert "blue" in json.dumps(read_audit(audit, limit=1000)), "an ordinary command stays readable"


# -- 0.13.1: a failed secret command shows its path and its declared option names, nothing else

ALLOWED = re.compile(
    rf"ui|users|add|--role|--password|--password-stdin|--[a-z-]+={re.escape(REDACTION)}|{re.escape(REDACTION)}"
)


def _only_path_and_names(lines: list[dict[str, object]]) -> None:
    """Every word of a refused secret command's record is its path, an option name or the marker."""
    assert lines, "the refusal is audited"
    for entry in lines:
        words = str(entry.get("command", "")).split()
        detail = entry.get("detail") or {}
        assert isinstance(detail, dict)
        words += [str(word) for word in detail.get("argv", [])]
        assert all(ALLOWED.fullmatch(word) for word in words), (words, entry)


@pytest.mark.parametrize(
    "token",
    [
        ["-p", TYPED],
        [f"-p={TYPED}"],
        [f"-p{TYPED}"],
        ["--passwrod", TYPED],
        [f"--passwrod={TYPED}"],
        ["--pass", TYPED],
        [f"--pa={TYPED}"],
        ["-x", "--role", "viewer", "-q", TYPED],
        ["-v", "-p", TYPED],
        ["--pass", "-p", TYPED],
        ["--passwrod", "--oops", TYPED],
        ["--", "-p", TYPED],
        ["--", TYPED],
        [TYPED],
        ["--role", TYPED, "x"],
        ["--role", "viewer", TYPED],
        ["-p", f"--{TYPED}"],
        ["--password", f"--{TYPED}"],
        ["-p", f"-{TYPED}"],
        ["--pass", f"-{TYPED}"],
    ],
)
@pytest.mark.parametrize("shape", ["argv", "inline", "split", "background", "mixed"])
def test_a_failed_secret_command_shows_only_its_path_and_option_names(
    chassis: Chassis, token: list[str], shape: str
) -> None:
    who = _tokens(chassis)
    body: dict[str, object] = {"command": "ui users add", "args": {"argv": ["anna", *token]}}
    if shape == "inline":
        body = {"command": " ".join(["ui users add anna", *token]), "args": {}}
    elif shape == "split":
        body = {"command": "ui", "args": {"argv": ["users", "add", "anna", *token]}}
    elif shape == "mixed":  # what 'kdx --remote' sends: the name in the command, the rest in argv
        body = {"command": "ui users add anna", "args": {"argv": token}}
    elif shape == "background":
        body["background"] = True
    status, data, _ = call(chassis, "POST", "/api/v1/rpc", who["boss"], body)
    assert status >= 400 and "did not parse" in data["error"], data
    assert "anna" not in json.dumps(data) or shape in ("argv", "background", "split"), data
    assert TYPED not in json.dumps(data), data
    shown = json.dumps(data)
    assert "unrecognized" not in shown and "invalid choice" not in shown, data
    audit = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    lines = [e for e in read_audit(audit, limit=1000) if e.get("action") in ("rpc", "job")]
    assert TYPED not in json.dumps(lines), lines
    _only_path_and_names(lines)


def test_a_command_that_ran_keeps_its_words_in_the_audit(chassis: Chassis) -> None:
    who = _tokens(chassis)
    status, data, _ = _run(chassis, who["boss"], "ui users add", ["tess", "--role", "viewer"])
    assert status in (200, 202) or "did not parse" not in str(data), data
    audit = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    assert "tess" in json.dumps(read_audit(audit, limit=1000))


def test_hide_undeclared_keeps_only_the_path_and_declared_option_names() -> None:
    rules = Strict(frozenset({"--role", "--password"}), 0)
    hidden = REDACTION
    cases = {
        ("anna", "-v", "-p", "V"): [hidden] * 4,
        ("--password", "-p", "V"): ["--password", hidden, hidden],
        ("--password", "--V"): ["--password", hidden],
        ("-p", "-Secret"): [hidden, hidden],
        ("--role", "V", "x"): ["--role", hidden, hidden],
        ("--role=V",): [f"--role={hidden}"],
        ("--", "--role", "V"): [hidden] * 3,
        ("anna", "--role", "viewer", "V"): [hidden, "--role", hidden, hidden],
    }
    for given, wanted in cases.items():
        assert hide_undeclared(list(given), rules) == wanted, given
    path = rules._replace(skip=3)
    assert hide_undeclared(["ui", "users", "add", "anna", "-p", "V"], path) == [
        *("ui", "users", "add", hidden, hidden, hidden)
    ]
    assert hide_undeclared(["ui", "users", "add"], path) == ["ui", "users", "add"]
    assert hide_undeclared([5, "x"], rules) == [hidden, hidden]


def test_known_flags_counts_the_path_words_of_a_dotted_command() -> None:
    declare_command(("zz", "put"), ("--token", "--note"))
    assert known_flags(["zz", "put", "x"]).skip == 2  # type: ignore[union-attr]
    assert known_flags(["zz.put", "x"]).skip == 1  # type: ignore[union-attr]
    assert known_flags(["zz", "other"]) is None
