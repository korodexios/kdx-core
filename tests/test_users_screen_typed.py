"""M8: 'kdx ui users add|passwd' take no password typed on a command line.

The Users screen sends the password as a named value of the request body; a value typed after
'--password' (in a terminal, or as an argv token over the control plane) would sit in the shell
history and in the job's command line, so it is refused and hidden from help. The terminal twin
is 'kdx users add NAME --password-stdin'.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from korodexios_core.cli.entry import main
from korodexios_core.constants import REDACTION
from korodexios_core.kernel.audit import AUDIT_FILE_NAME, read_audit
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.cli_contract import CliArgument, add_command_arguments
from korodexios_core.kernel.typed_secrets import Strict, mask_tokens, masked_message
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


# -- 0.13.1: the value after ANY unrecognized option of a secret command is hidden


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
    ],
)
@pytest.mark.parametrize("shape", ["argv", "inline", "split"])
def test_a_value_after_an_unrecognized_option_is_hidden_everywhere(
    chassis: Chassis, token: list[str], shape: str
) -> None:
    who = _tokens(chassis)
    if shape == "argv":
        status, data, _ = _run(chassis, who["boss"], "ui users add", ["anna", *token])
    elif shape == "inline":
        status, data, _ = _run(chassis, who["boss"], " ".join(["ui users add anna", *token]), [])
    else:
        status, data, _ = _run(chassis, who["boss"], "ui", ["users", "add", "anna", *token])
    assert status >= 400 and "did not parse" in data["error"], data
    assert TYPED not in json.dumps(data), data
    audit = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    lines = [e for e in read_audit(audit, limit=1000) if e.get("action") == "rpc"]
    assert lines and TYPED not in json.dumps(lines), lines


def test_a_known_harmless_option_stays_visible_in_a_secret_command(chassis: Chassis) -> None:
    who = _tokens(chassis)
    status, data, _ = _run(
        chassis, who["boss"], "ui users add", ["anna", "--role", "viewer", "-p", "S"]
    )
    assert status >= 400 and data["error"].endswith("unrecognized arguments: -p " + REDACTION), data
    audit = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    shown = json.dumps([e for e in read_audit(audit, limit=1000) if e.get("action") == "rpc"])
    assert "viewer" in shown and '"S"' not in shown, shown


def test_strict_masking_hides_the_value_of_every_unknown_option() -> None:
    known = Strict(frozenset({"--role", "--password", "--limit"}), 1)
    hidden = REDACTION
    tokens = ["anna", "--role", "viewer", "-p", "a", "-q=b", "-zc", "--oops", "d"]
    assert mask_tokens(tokens, known) == [
        "anna", "--role", "viewer", "-p", hidden, f"-q={hidden}", f"-z{hidden}",
        "--oops", hidden,
    ]  # fmt: skip
    assert mask_tokens(["--limit", "-5", "-p", "a"], known) == ["--limit", "-5", "-p", hidden]
    assert mask_tokens(["-p", "--role", "viewer"], known) == ["-p", "--role", "viewer"]
    message = "unrecognized arguments: -p secret -q=zz"
    assert (
        masked_message(message, ["-p", "secret", "-q=zz"], known)
        == f"unrecognized arguments: -p {hidden} -q={hidden}"
    )


def test_strict_masking_hides_every_token_that_is_not_declared() -> None:
    known = Strict(frozenset({"--role", "--password"}), 1)
    hidden = REDACTION
    cases = {  # an option that follows an unknown option does not hide the real value
        ("anna", "-v", "-p", "V"): ["anna", "-v", "-p", hidden],
        ("anna", "--pass", "-p", "V"): ["anna", "--pass", "-p", hidden],
        ("anna", "--passwrod", "--oops", "V"): ["anna", "--passwrod", "--oops", hidden],
        ("anna", "--", "-p", "V"): ["anna", "--", hidden, hidden],
        ("anna", "--", "V"): ["anna", "--", hidden],
        ("anna", "V"): ["anna", hidden],  # an extra positional
        ("anna", "--role", "viewer", "V"): ["anna", "--role", "viewer", hidden],
        ("anna", "-v", "--role", "viewer", "-p", "V"): [
            *("anna", "-v", "--role", "viewer", "-p", hidden)
        ],
        ("anna", "--password", "-p", "V"): ["anna", "--password", "-p", hidden],
    }  # fmt: skip
    for given, wanted in cases.items():
        assert mask_tokens(list(given), known) == wanted, given
    assert mask_tokens(["users", "add", "anna", "V"], known._replace(skip=2)) == [
        "users", "add", "anna", hidden,
    ]  # fmt: skip
    many = Strict(frozenset(), None)  # a command with a list of bare words keeps them
    assert mask_tokens(["a", "b", "c"], many) == ["a", "b", "c"]


@pytest.mark.parametrize(
    "token",
    [
        ["-v", "-p", TYPED],
        ["--pass", "-p", TYPED],
        ["--passwrod", "--oops", TYPED],
        ["--", "-p", TYPED],
        ["--", TYPED],
        [TYPED],
        ["--role", "viewer", TYPED],
    ],
)
@pytest.mark.parametrize("shape", ["argv", "inline", "split", "background"])
def test_no_token_of_a_failed_secret_command_shows_the_value(
    chassis: Chassis, token: list[str], shape: str
) -> None:
    who = _tokens(chassis)
    body: dict[str, object] = {"command": "ui users add", "args": {"argv": ["anna", *token]}}
    if shape == "inline":
        body = {"command": " ".join(["ui users add anna", *token]), "args": {}}
    elif shape == "split":
        body = {"command": "ui", "args": {"argv": ["users", "add", "anna", *token]}}
    elif shape == "background":
        body["background"] = True
    status, data, _ = call(chassis, "POST", "/api/v1/rpc", who["boss"], body)
    assert status >= 400 and "did not parse" in data["error"], data
    assert TYPED not in json.dumps(data), data
    audit = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    lines = [e for e in read_audit(audit, limit=1000) if e.get("action") in ("rpc", "job")]
    assert lines and TYPED not in json.dumps(lines), lines
