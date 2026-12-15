"""Hardening phase 8: a secret typed into the command string never reaches the audit log."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from korodexios_core.constants import REDACTION
from korodexios_core.kernel.audit import AuditLog, mask_command
from korodexios_core.kernel.typed_secrets import declare_command
from korodexios_core.kernel.users import Caller

from .test_realtime_webhooks import Client, live, upgrade_headers

__all__ = ["live"]  # the fixture, imported for pytest

SECRET = "s3cr3t-value-123"


@pytest.mark.parametrize(
    "command",
    [
        f"deploy push --token {SECRET}",
        f"deploy push --api-key={SECRET}",
        f"mirror add https://bob:{SECRET}@example.org/repo",
    ],
)
def test_the_recorded_command_is_masked(tmp_path: Path, command: str) -> None:
    audit = AuditLog(tmp_path / "audit.jsonl")
    audit.record("rpc", caller=Caller("bob", "operator", "user"), outcome="ok", command=command)
    line = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert SECRET not in line
    assert json.loads(line)["command"].split()[0] == command.split()[0]


def test_an_outcome_that_quotes_the_arguments_is_masked(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "audit.jsonl")
    outcome = f"refused 404: unrecognized arguments: --password={SECRET}"
    audit.record("rpc", caller=None, outcome=outcome, command="hello")
    entry = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert SECRET not in entry["outcome"] and entry["outcome"].startswith("refused 404:")


def test_mask_command_keeps_plain_words() -> None:
    assert mask_command("heartbeat status --json") == "heartbeat status --json"
    assert mask_command("") == ""


def test_a_websocket_command_is_masked_in_the_audit(live: object) -> None:
    chassis = live
    port = chassis.ipc.discovery.port  # type: ignore[attr-defined]
    client = Client(port, upgrade_headers(chassis.ipc.discovery_token))  # type: ignore[attr-defined]
    try:
        client.until("hello")
        client.send({"type": "rpc", "id": 1, "command": f"nosuch --password {SECRET}"})
        client.until("result")
    finally:
        client.close()
    text = chassis.audit.path.read_text(encoding="utf-8")  # type: ignore[attr-defined]
    assert "ws-rpc" in text and SECRET not in text


TOKV = "TOKV1-secret"


@pytest.mark.parametrize("outcome", ["refused: needs admin", "ok"])
def test_an_argv_list_detail_is_masked_like_the_argv_of_a_mapping(
    tmp_path: Path, outcome: str
) -> None:
    """The MCP route records 'detail=argv' (a list) with the path as the command."""
    declare_command(("deploy", "push"), ("--token", "--env"))
    audit = AuditLog(tmp_path / "audit.jsonl")
    argv = ["--token", TOKV, "--env", "prod"]
    audit.record("mcp", caller=None, outcome=outcome, command="deploy push", detail=argv)
    audit.record("rpc", caller=None, outcome=outcome, command="deploy push", detail={"argv": argv})
    lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert TOKV not in lines
    listed, mapped = (json.loads(line)["detail"] for line in lines.splitlines())
    assert listed == mapped["argv"]
    kept = "prod" if outcome == "ok" else REDACTION  # a command that ran keeps harmless values
    assert listed == ["--token", REDACTION, "--env", kept]


def test_a_refused_list_detail_keeps_only_option_names(tmp_path: Path) -> None:
    declare_command(("ui", "users", "add"), ("--role", "--password"))  # as the chassis does
    audit = AuditLog(tmp_path / "audit.jsonl")
    argv = ["anna", "--role", "VALV", "-p", "W"]
    audit.record("mcp", caller=None, outcome="refused: no", command="ui users add", detail=argv)
    audit.record(
        "mcp", caller=None, outcome="refused: no", command="ui", detail=["users", "add", *argv]
    )
    first, split = (
        json.loads(line) for line in (tmp_path / "audit.jsonl").read_text().splitlines()
    )
    assert first["detail"] == [REDACTION, "--role", *[REDACTION] * 3]  # -p: not declared
    assert split["detail"] == ["users", "add", REDACTION, "--role", *[REDACTION] * 3]


WSV = "WSV9"


@pytest.mark.parametrize(
    ("outcome", "hidden"),
    [
        ("status 404", True),
        ("status 400", True),
        ("status 500", True),
        ("status 200", False),
        ("status 202", False),
        ("failed: boom", True),
        ("exit 0", False),
    ],
)
def test_a_websocket_outcome_gets_the_strict_rule_when_it_failed(
    tmp_path: Path, outcome: str, hidden: bool
) -> None:
    """The realtime route records 'status N'; a failed call hides every undeclared token."""
    declare_command(("ui", "users", "add"), ("--role", "--password"))
    audit = AuditLog(tmp_path / "audit.jsonl")
    argv = ["anna", "-p", WSV]
    detail = {"argv": argv}
    audit.record("ws-rpc", caller=None, outcome=outcome, command="ui users add", detail=detail)
    entry = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert entry["detail"]["argv"] == ([REDACTION] * 3 if hidden else argv)


def test_a_failed_secret_command_over_the_websocket_leaks_no_token(live: object) -> None:
    chassis = live
    port = chassis.ipc.discovery.port  # type: ignore[attr-defined]
    client = Client(port, upgrade_headers(chassis.ipc.discovery_token))  # type: ignore[attr-defined]
    try:
        client.until("hello")
        args = {"argv": ["anna", "-p", WSV]}
        sent = {"type": "rpc", "id": 1, "command": "ui users add", "args": args}
        client.send(sent)
        answer = client.until("result")
        client.send({**sent, "id": 2, "command": "ui users add anna -p " + WSV, "args": {}})
        second = client.until("result")
    finally:
        client.close()
    assert answer["status"] >= 400 and second["status"] >= 400
    assert WSV not in json.dumps([answer, second])  # as generic as /api/v1/rpc
    text = chassis.audit.path.read_text(encoding="utf-8")  # type: ignore[attr-defined]
    assert "ws-rpc" in text and WSV not in text


DOTV = "DOTV7"


@pytest.mark.parametrize(
    ("command", "argv"),
    [
        ("ui users.add", ["anna", "-p", DOTV]),
        ("ui.users.add", ["anna", "-p", DOTV]),
        ("ui users/add", ["anna", "-p", DOTV]),
        ("ui", ["users.add", "anna", "-p", DOTV]),
    ],
)
def test_a_dotted_path_word_is_masked_as_the_secret_command(
    tmp_path: Path, command: str, argv: list[str]
) -> None:
    declare_command(("ui", "users", "add"), ("--role", "--password"))
    audit = AuditLog(tmp_path / "audit.jsonl")
    audit.record("mcp", caller=None, outcome="refused: no", command=command, detail=argv)
    audit.record(
        "rpc", caller=None, outcome="refused 404: x", command=command, detail={"argv": argv}
    )
    audit.record(
        "ws-rpc", caller=None, outcome="status 400", command=command, detail={"argv": argv}
    )
    text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert DOTV not in text and "anna" not in text


def test_a_dotted_word_over_the_websocket_and_rpc_shows_no_token(live: object) -> None:
    chassis = live
    port = chassis.ipc.discovery.port  # type: ignore[attr-defined]
    client = Client(port, upgrade_headers(chassis.ipc.discovery_token))  # type: ignore[attr-defined]
    try:
        client.until("hello")
        args = {"argv": ["anna", "-p", DOTV]}
        client.send({"type": "rpc", "id": 1, "command": "ui users.add", "args": args})
        answer = client.until("result")
    finally:
        client.close()
    status, body = chassis.ipc.handle_rpc(  # type: ignore[attr-defined]
        {"command": "ui users.add", "args": {"argv": ["anna", "-p", DOTV]}}
    )
    assert answer["status"] >= 400 and status >= 400
    assert DOTV not in json.dumps([answer, body]) and "anna" not in json.dumps([answer, body])
    text = chassis.audit.path.read_text(encoding="utf-8")  # type: ignore[attr-defined]
    assert "ws-rpc" in text and DOTV not in text
