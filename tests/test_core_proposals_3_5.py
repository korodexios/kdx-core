"""Core proposals #3-#5: lazy diagnostics, MCP outcome codes, a short kdx_health."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from kdx_core import Chassis, ChassisOptions
from kdx_core.exceptions import ModuleContractError
from kdx_core.kernel.cli_contract import CliCommand
from kdx_core.kernel.contract import Module, ModuleSpec
from kdx_core.kernel.diagnostics import DiagnosticCheck
from kdx_core.kernel.mcp import McpServer, command_tools
from kdx_core.kernel.mcp_outcomes import with_outcome
from kdx_core.kernel.registry import RegisteredModule
from kdx_core.modules.mcp_server.health import health_summary, health_tool

from .test_mcp import rpc


class CountedModule(Module):
    """A module whose diagnostics count how often the chassis ran them."""

    name = "counted"
    description = "Counts its diagnostics."
    version = "0.1.0"

    def __init__(self) -> None:
        super().__init__()
        self.runs = 0

    def diagnostics(self) -> tuple[DiagnosticCheck, ...]:
        self.runs += 1
        return (
            DiagnosticCheck("ledger", "the ledger is behind\nsecond line", severity="warning"),
            DiagnosticCheck("index", "fine", severity="info"),
        )


def quiet_chassis(project_root: Path) -> Chassis:
    return Chassis.create(
        ChassisOptions(
            home=project_root,
            environ={},
            cli_overrides={"core.log.file_enabled": False, "core.ipc.enabled": False},
        )
    )


# -- #3 diagnostics run when read ---------------------------------------------------------


def test_diagnostics_do_not_run_while_the_chassis_loads(project_root: Path) -> None:
    chassis = quiet_chassis(project_root)
    module = CountedModule()
    chassis.registry.register(module, ModuleSpec(name="counted"))
    chassis.initialize()
    try:
        assert chassis.exit_code == 0
        assert chassis.registry.failed() == []
        assert module.runs == 0  # loading and the exit code never asked for them
        report = chassis.health_report()
        assert module.runs == 1
        names = {check["name"] for check in report["diagnostics"]["checks"]}
        assert {"ledger", "index"} <= names
        chassis.health_report()
        chassis.registry.diagnostics()
        assert module.runs == 1  # once per process
        record = chassis.registry.require("counted")
        record.forget_checks()
        assert [check.name for check in record.checks] == ["ledger", "index"]
        assert module.runs == 2
    finally:
        chassis.shutdown()


class BrokenChecks(Module):
    name = "broken"
    description = "Its diagnostics fail."
    version = "0.1.0"

    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error

    def diagnostics(self) -> tuple[DiagnosticCheck, ...]:
        raise self.error


@pytest.mark.parametrize("error", [RuntimeError("disk gone"), ModuleContractError("no context")])
def test_a_record_built_outside_a_registry_reads_failing_checks_as_none(
    error: Exception,
) -> None:
    record = RegisteredModule(spec=ModuleSpec(name="broken"), module=BrokenChecks(error))
    assert record.checks == ()
    assert record.as_dict()["diagnostics"] == []


# -- #4 outcome codes ----------------------------------------------------------------------


def handler(_request: Any) -> int:
    return 0


@pytest.mark.parametrize(
    ("codes", "fragment"),
    [
        ({0: "DONE"}, "4-127"),
        ({256: "BIG"}, "4-127"),
        ({True: "YES"}, "4-127"),
        ({30: " "}, "name"),
    ],
)
def test_outcome_codes_must_be_exit_codes_with_names(codes: dict[Any, str], fragment: str) -> None:
    with pytest.raises(ValueError, match=fragment):
        CliCommand(name="kb", handler=handler, outcome_codes=codes)


def test_outcome_codes_are_results_not_errors_and_children_inherit_them() -> None:
    commands = [
        CliCommand(
            name="kb",
            outcome_codes={10: "NO_WORK"},
            subcommands=(
                CliCommand(name="health", handler=handler, outcome_codes={30: "HELD"}),
                CliCommand(name="find", handler=handler),
            ),
        ),
        CliCommand(name="plain", handler=handler),
    ]
    answers: dict[str, Any] = {}

    def run(path: str, _argv: list[str]) -> Any:
        return answers[path]

    tools = {tool.name: tool for tool in command_tools(commands, run)}
    assert "10 NO_WORK, 30 HELD" in tools["kb_health"].description
    assert "10 NO_WORK" in tools["kb_find"].description
    assert "results, not errors" not in tools["plain"].description

    answers["kb health"] = ("waiting", {"exit_code": 30, "output": "waiting"}, True)
    assert tools["kb_health"].call({}) == (
        "waiting",
        {"exit_code": 30, "output": "waiting", "outcome": "HELD"},
        False,
    )
    answers["kb find"] = ("none", {"exit_code": 10}, True)
    assert tools["kb_find"].call({})[1]["outcome"] == "NO_WORK"
    answers["kb health"] = ("broken", {"exit_code": 2}, True)
    assert tools["kb_health"].call({})[2] is True  # an undeclared code is still a failure
    answers["plain"] = ("held", {"exit_code": 30}, True)
    assert tools["plain"].call({})[2] is True  # the codes belong to the kb tree only

    server = McpServer(tools=lambda: list(tools.values()), role=lambda: "admin")
    answers["kb health"] = ("waiting", {"exit_code": 30}, True)
    result = server.handle(rpc("tools/call", {"name": "kb_health"}))["result"]
    assert result["isError"] is False and result["structuredContent"]["outcome"] == "HELD"


def test_a_refused_call_stays_an_error_whatever_the_outcome_codes_say() -> None:
    held = {30: "HELD"}
    refused = ("refused (403): role", {"status": 403, "error": "role"}, True)
    assert with_outcome(refused, held) == refused
    assert with_outcome(("x", None, True), held) == ("x", None, True)
    assert with_outcome(("x", {"exit_code": True}, True), held)[2] is True
    assert with_outcome(("ok", {"exit_code": 0}, False), {}) == ("ok", {"exit_code": 0}, False)


# -- #5 a short kdx_health -----------------------------------------------------------------


def test_kdx_health_summarises_and_names_only_the_checks_that_are_not_ok(
    project_root: Path,
) -> None:
    chassis = quiet_chassis(project_root)
    chassis.registry.register(CountedModule(), ModuleSpec(name="counted"))
    chassis.initialize()
    try:
        report = chassis.health_report()
    finally:
        chassis.shutdown()
    summary = health_summary(report)
    assert summary["version"] == report["app"]["version"]
    assert summary["daemon"] is False
    assert summary["modules"]["total"] == report["modules"]["total"]
    assert summary["failed"] == []
    ledger = [item for item in summary["problems"] if item["name"] == "ledger"]
    assert ledger == [
        {
            "module": "counted",
            "name": "ledger",
            "severity": "warning",
            "message": "the ledger is behind",
        }
    ]
    assert all(item["severity"] in ("warning", "error") for item in summary["problems"])
    assert len(json.dumps(report)) > 5 * len(json.dumps(summary))

    text, structured, is_error = health_tool(report, {})
    assert not is_error and structured == summary and json.loads(text) == summary
    _text, one, is_error = health_tool(report, {"module": "counted"})
    assert not is_error and one["name"] == "counted" and one["diagnostics"]
    text, _structured, is_error = health_tool(report, {"module": "nope"})
    assert is_error and "counted" in text
    assert health_tool(report, {"detail": True})[1] == report


def test_kdx_health_passes_an_unreachable_daemon_through() -> None:
    answer = {"daemon": "unreachable", "error": "refused"}
    assert health_tool(answer, {})[1] == answer
    assert health_summary({"app": {}, "ipc": {"running": True}})["daemon"] is True
