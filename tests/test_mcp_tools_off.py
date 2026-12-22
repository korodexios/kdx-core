"""'modules.mcp.tools_off': a tool that is turned off is not listed, not callable, not mentioned."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.mcp import INVALID_PARAMS
from kdx_core.modules.mcp_server.agents_view import AGENTS_PATH
from kdx_core.modules.mcp_server.application import application_server
from kdx_core.modules.mcp_server.offered import instructions

from .test_hardening_mcp_ceiling import started
from .test_ipc import base_args
from .test_mcp import post, rpc, serve

OFF = ["kdx_proposal_draft", " wiki search ", "heartbeat_status", ""]
GONE = {"kdx_proposal_draft", "wiki_search", "heartbeat_status"}


@pytest.fixture()
def narrowed(project_root: Path) -> Any:
    chassis = started(project_root, **{"modules.mcp.tools_off": OFF})
    yield chassis
    chassis.shutdown()


def configured(root: Path, value: str) -> None:
    (root / "kdx.local.yml").write_text(
        f"modules:\n  mcp:\n    tools_off: {value}\n", encoding="utf-8"
    )


def names(reply: dict[str, Any]) -> set[str]:
    return {tool["name"] for tool in reply["result"]["tools"]}


@pytest.mark.parametrize("role", ["contributor", "operator", "admin"])
def test_http_neither_lists_nor_runs_a_tool_that_is_off(narrowed: Chassis, role: str) -> None:
    base = narrowed.ipc.discovery.base_url()  # type: ignore[union-attr]
    token = narrowed.users.add(f"agent-{role}", role)  # type: ignore[union-attr]
    listed = names(post(base, rpc("tools/list"), token)[1])
    assert "kdx_health" in listed and not listed & GONE
    for name in sorted(GONE):
        call = rpc("tools/call", {"name": name, "arguments": {}})
        assert post(base, call, token)[1]["error"]["code"] == INVALID_PARAMS
    started_with = post(base, rpc("initialize", {}), token)[1]["result"]["instructions"]
    assert not [name for name in GONE if name in started_with]


def test_stdio_neither_lists_nor_runs_a_tool_that_is_off(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], project_root: Path
) -> None:
    configured(project_root, "[kdx_proposal_draft, heartbeat_status]")
    call = rpc("tools/call", {"name": "heartbeat_status", "arguments": {}}, 2)
    replies = serve(monkeypatch, capsys, project_root, [rpc("tools/list"), call])
    assert "kdx_health" in names(replies[0])
    assert not names(replies[0]) & {"kdx_proposal_draft", "heartbeat_status"}
    assert replies[1]["error"]["code"] == INVALID_PARAMS


def test_an_agent_without_the_console_gets_the_same_switch(narrowed: Chassis) -> None:
    module = narrowed.registry.get("mcp").module  # type: ignore[union-attr]
    probe = {"name": "none"}
    server = application_server(
        narrowed.registry,
        lambda _path, _argv: ("", probe, False),
        lambda: "admin",
        module.logger,
        lambda: {tool.name for tool in open_server.tools()},
    )
    open_server = application_server(
        narrowed.registry,
        lambda _path, _argv: ("", probe, False),
        lambda: "admin",
        module.logger,
        frozenset,
    )
    assert names(server.handle(rpc("tools/list"))) == set()


def test_the_agents_screen_and_the_terminal_show_what_is_left(
    narrowed: Chassis, project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, answer = narrowed.ipc.discovery.request(AGENTS_PATH)  # type: ignore[union-attr]
    assert not {tool["name"] for tool in answer["tools"]} & GONE
    configured(project_root, "[kdx_logs]")
    assert main([*base_args(project_root), "mcp", "tools"]) == 0
    out = capsys.readouterr().out
    assert "modules.mcp.tools_off: kdx_logs" in out and out.count("kdx_logs") == 1


def test_doctor_names_a_typo_and_is_quiet_about_the_rest(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configured(project_root, "[kdx_proposal_draft, kdx_proposl_draft, wiki search]")
    assert main([*base_args(project_root), "doctor"]) == 0
    out = capsys.readouterr().out
    assert "tools_off names no tool of this project: kdx_proposl_draft" in " ".join(out.split())
    configured(project_root, "[kdx_proposal_draft]")
    assert main([*base_args(project_root), "doctor"]) == 0
    assert "tools_off" not in capsys.readouterr().out


@pytest.mark.parametrize("value", ["{kdx_logs: true}", "{kdx_logs: false}", "kdx_logs"])
def test_a_slip_in_the_file_opens_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    project_root: Path,
    value: str,
) -> None:
    configured(project_root, value)
    replies = serve(monkeypatch, capsys, project_root, [rpc("tools/list")])
    assert "kdx_health" in names(replies[0]) and "kdx_logs" not in names(replies[0])
    assert main([*base_args(project_root), "doctor"]) == 0
    assert ("tools_off is no list" in capsys.readouterr().out) is value.startswith("{")


def test_the_first_words_name_only_what_the_agent_gets() -> None:
    assert "kdx_proposal_draft" in instructions((), "contributor")
    assert "kdx_proposal_draft" not in instructions((), "viewer")
    text = instructions({"kdx_health", "wiki_search", "kdx_proposal_draft"}, "admin")
    assert "kdx_health" not in text and "wiki_search" not in text and "kdx_proposal" not in text
    assert "kdx://wiki/internal)." in text
