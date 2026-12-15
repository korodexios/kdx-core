"""Hardening phase 8: a secret typed into the command string never reaches the audit log."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from korodexios_core.constants import REDACTION
from korodexios_core.kernel.audit import AuditLog, failed_outcome, mask_command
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


@pytest.mark.parametrize(
    ("outcome", "failed"),
    [
        ("ok", False),
        ("exit 0", False),
        ("exit 1", False),
        ("started 4f2a", False),
        ("finished exit 0", False),
        ("cancelled exit 1", False),
        ("status 200", False),
        ("status 202", False),
        ("denied: needs operator", True),
        ("refused 404: no", True),
        ("refused: no", True),
        ("failed: boom", True),
        ("status 403", True),
        ("unauthenticated", True),
        ("some new outcome", True),
        ("", True),
    ],
)
def test_only_a_known_success_is_not_failed(outcome: str, failed: bool) -> None:
    assert failed_outcome(outcome) is failed


PATHV = "PATHV3"


@pytest.mark.parametrize(
    ("command", "argv"),
    [
        (f"ui users.add.{PATHV}N -p {PATHV}", []),
        ("ui", [f"users.add.{PATHV}N", "-p", PATHV]),
        (f"ui.users.passwd.{PATHV}N.{PATHV}", []),
        (f"ui users add {PATHV}N -v -p {PATHV}", []),
    ],
)
def test_tokens_glued_to_a_dotted_path_word_are_masked(
    tmp_path: Path, command: str, argv: list[str]
) -> None:
    declare_command(("ui", "users", "add"), ("--role", "--password"))
    declare_command(("ui", "users", "passwd"), ("--password",))
    audit = AuditLog(tmp_path / "audit.jsonl")
    detail = {"argv": argv} if argv else None
    audit.record(
        "rpc", caller=None, outcome="denied: needs operator", command=command, detail=detail
    )
    text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert PATHV not in text
    assert mask_command(command, True).count(PATHV) == 0


@pytest.fixture
def no_declared_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Forget what earlier tests declared, so only the booting chassis declares secrets."""
    from korodexios_core.kernel import typed_secrets

    monkeypatch.setattr(typed_secrets, "_COMMANDS", {})


def test_a_viewer_refused_at_the_route_leaves_no_token_in_the_audit(
    no_declared_secrets: None, live: object
) -> None:
    """A fresh daemon, the viewer is the first caller: 'denied' is recorded before any parse."""
    import urllib.error
    import urllib.request

    chassis = live
    port = chassis.ipc.discovery.port  # type: ignore[attr-defined]
    token = chassis.users.add("watcher", "viewer")  # type: ignore[attr-defined]
    bodies = [
        {"command": f"ui users add {PATHV}N -v -p {PATHV}"},
        {"command": "ui users add", "args": {"argv": [f"{PATHV}N", "-p", PATHV]}},
        {"command": f"ui users.add {PATHV}N -p {PATHV}"},
    ]
    for body in bodies:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/v1/rpc",
            data=json.dumps(body).encode(),
            headers={"X-Kdx-Token": token, "Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(request, timeout=10)
        assert refused.value.code == 403
        assert PATHV not in refused.value.read().decode()
    text = chassis.audit.path.read_text(encoding="utf-8")  # type: ignore[attr-defined]
    assert "denied" in text and PATHV not in text
