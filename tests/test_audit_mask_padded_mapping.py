"""A padded path word or a mapping value of a refused secret command never reaches the audit."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from korodexios_core.constants import REDACTION
from korodexios_core.kernel.audit import AuditLog, redact_detail
from korodexios_core.kernel.cli_contract import CliCommand
from korodexios_core.kernel.typed_secrets import Strict, declare_command, known_flags, path_parts

from .test_realtime_webhooks import Client, live, upgrade_headers

__all__ = ["live"]  # the fixture, imported for pytest

ADD_FLAGS = ("--role", "--password")


@pytest.mark.parametrize(
    "words",
    [
        ["ui", "users", " add", "nm", "-p", "V"],
        ["ui", "users", "add\t", "nm", "-p", "V"],
        ["ui", " users", " add", "nm", "-p", "V"],
        ["ui", "\tusers.add ", "nm", "-p", "V"],
    ],
)
def test_a_padded_path_word_names_the_secret_command(words: list[str]) -> None:
    declare_command(("ui", "users", "add"), ADD_FLAGS)
    found = known_flags(words)
    assert found is not None and found.flags == frozenset(ADD_FLAGS)
    assert found.skip == len(words) - 3


@pytest.mark.parametrize("word", [" add", "add\t", "\nadd ", "add"])
def test_find_and_the_masking_read_a_path_word_alike(word: str) -> None:
    leaf = CliCommand(name="add", help="x", handler=lambda request: 0)
    group = CliCommand(name="users", help="x", subcommands=(leaf,))
    assert group.find(word) is leaf
    assert path_parts(word) == ["add"]


def test_a_dotted_padded_word_splits_into_clean_parts() -> None:
    assert path_parts(" users.add\t") == ["users", "add"]
    assert path_parts("ui/ users") == ["ui", "users"]
    assert path_parts(" ") == []


PADV = "PADV5"


@pytest.mark.parametrize(
    ("command", "argv"),
    [
        ("ui users", [" add", "nmA", "-p", PADV]),
        ("ui", ["users", "add\t", "nmB", "--passwrod", PADV]),
        ("ui", [" users", " add", "nmC", "-p", PADV]),
    ],
)
@pytest.mark.parametrize("outcome", ["refused 404: x", "status 400", "refused 403", "status 403"])
def test_a_padded_path_word_in_argv_is_masked_in_the_audit(
    tmp_path: Path, command: str, argv: list[str], outcome: str
) -> None:
    declare_command(("ui", "users", "add"), ADD_FLAGS)
    audit = AuditLog(tmp_path / "audit.jsonl")
    audit.record("rpc", caller=None, outcome=outcome, command=command, detail={"argv": argv})
    text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert PADV not in text and "nmA" not in text and "nmB" not in text and "nmC" not in text


MAPV = "MAPV6"


@pytest.mark.parametrize(
    "detail",
    [
        {"name": "nmD", "pasword": MAPV},
        {"name": "nmE", "role": MAPV},
        {"name": "nmF", "password": MAPV, "colour": [MAPV, "x"]},
    ],
)
def test_every_mapping_value_of_a_refused_secret_command_is_masked(
    tmp_path: Path, detail: dict[str, Any]
) -> None:
    declare_command(("ui", "users", "add"), ADD_FLAGS)
    audit = AuditLog(tmp_path / "audit.jsonl")
    command = "ui users add"
    audit.record("rpc", caller=None, outcome="refused 404: x", command=command, detail=detail)
    entry = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert MAPV not in json.dumps(entry) and "nm" not in json.dumps(entry["detail"])
    assert sorted(entry["detail"]) == sorted(detail)  # the keys stay


def test_a_strict_mapping_sends_its_argv_through_the_option_names_rule() -> None:
    strict = Strict(frozenset(ADD_FLAGS))
    shown = redact_detail({"argv": ["anna", "--role", "admin", "-p", MAPV], "x": 3}, strict)
    assert shown == {"argv": [REDACTION, "--role", REDACTION, REDACTION, REDACTION], "x": REDACTION}


def test_a_lenient_mapping_keeps_its_harmless_values() -> None:
    shown = redact_detail({"name": "anna", "role": "operator", "pasword": "kept", "token": "T"})
    assert shown == {"name": "anna", "role": "operator", "pasword": "kept", "token": REDACTION}


def test_a_successful_secret_command_is_audited_as_before(tmp_path: Path) -> None:
    declare_command(("ui", "users", "add"), ADD_FLAGS)
    audit = AuditLog(tmp_path / "audit.jsonl")
    detail = {"name": "anna", "role": "operator", "password": MAPV}
    audit.record("rpc", caller=None, outcome="exit 0", command="ui users add", detail=detail)
    audit.record("ws-rpc", caller=None, outcome="status 200", command="ui users add", detail=detail)
    for line in (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines():
        shown = json.loads(line)["detail"]
        assert shown == {"name": "anna", "role": "operator", "password": REDACTION}


LIVEV = "LIVEV8"
SHAPES = [
    ("pad-argv", {"command": "ui users", "args": {"argv": [" add", "nmA", "-p", LIVEV + "a"]}}),
    (
        "tab-argv",
        {"command": "ui", "args": {"argv": ["users", "add\t", "nmB", "--passwrod", LIVEV + "b"]}},
    ),
    ("pad-only", {"command": "ui", "args": {"argv": [" users", " add", "nmC", "-p", LIVEV + "c"]}}),
    ("map-key", {"command": "ui users add", "args": {"name": "nmD", "pasword": LIVEV + "d"}}),
    ("map-choice", {"command": "ui users add", "args": {"name": "nmE", "role": LIVEV + "e"}}),
    # a NAME in argv: the tokens parse, then the mapping value fails its own check
    ("argv-key", {"command": "ui users add", "args": {"argv": ["nmG"], "pasword": LIVEV + "g"}}),
    ("argv-choice", {"command": "ui users add", "args": {"argv": ["nmH"], "role": LIVEV + "h"}}),
]


def _rpc(port: int, token: str, body: dict[str, Any]) -> tuple[int, str]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/v1/rpc",
        data=json.dumps(body).encode(),
        headers={"X-Kdx-Token": token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as refused:
        return refused.code, refused.read().decode()


def _ws(port: int, token: str, body: dict[str, Any]) -> tuple[int, str]:
    client = Client(port, upgrade_headers(token))
    try:
        client.until("hello")
        client.send({"type": "rpc", "id": 1, **body})
        answer = client.until("result")
    finally:
        client.close()
    return int(answer["status"]), json.dumps(answer)


@pytest.mark.parametrize("role", ["admin", "operator"])
def test_no_refused_shape_leaks_over_rpc_or_the_websocket(live: Any, role: str) -> None:
    chassis = live
    port = chassis.ipc.discovery.port
    token = chassis.ipc.discovery_token if role == "admin" else chassis.users.add("op", "operator")
    for label, body in SHAPES:
        secret = body["args"].get("argv", [""])[-1] if "argv" in body["args"] else LIVEV
        for route in (_rpc, _ws):
            status, answer = route(port, token, body)
            assert status >= 400, (label, route.__name__, answer)
            assert LIVEV not in answer and secret not in answer, (label, route.__name__, answer)
    text = chassis.audit.path.read_text(encoding="utf-8")
    assert "ws-rpc" in text and '"rpc"' in text
    assert LIVEV not in text
    for name in ("nmA", "nmB", "nmC", "nmD", "nmE", "nmG", "nmH"):
        assert name not in text


def test_a_successful_add_over_rpc_is_audited_as_in_0_13_0(live: Any) -> None:
    chassis = live
    port = chassis.ipc.discovery.port
    body = {
        "command": "ui users add",
        "args": {"argv": ["okname", "--role", "operator"], "password": LIVEV + "-long-enough-9"},
    }
    status, answer = _rpc(port, chassis.ipc.discovery_token, body)
    assert status == 200, answer
    entries = [json.loads(line) for line in chassis.audit.path.read_text("utf-8").splitlines()]
    added = [entry for entry in entries if entry.get("command") == "ui users add"]
    assert added and added[-1]["outcome"] == "exit 0"
    assert added[-1]["detail"] == {"argv": ["okname", "--role", "operator"], "password": REDACTION}
    assert LIVEV not in json.dumps(entries)


def test_an_ordinary_command_keeps_its_useful_error(live: Any) -> None:
    chassis = live
    port = chassis.ipc.discovery.port
    body = {"command": "ui manifest", "args": {"argv": ["--colour", "blueVAL"]}}
    status, answer = _rpc(port, chassis.ipc.discovery_token, body)
    assert status >= 400 and "--colour" in answer
    body = {"command": "ui manifest", "args": {"bogus": "plainVAL"}}
    status, answer = _rpc(port, chassis.ipc.discovery_token, body)
    assert status == 400 and "declares no argument 'bogus'" in answer
