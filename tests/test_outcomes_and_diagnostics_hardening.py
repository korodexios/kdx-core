"""Outcome codes and lazy diagnostics stay safe with a careless module (fixes after 0.10.0)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core import Chassis, ChassisOptions
from kdx_core.kernel.cli_contract import CliCommand
from kdx_core.kernel.contract import Module, ModuleSpec
from kdx_core.kernel.diagnostics import DiagnosticCheck
from kdx_core.kernel.hooks import CheckCache, collect_diagnostics
from kdx_core.kernel.mcp import command_tools
from kdx_core.kernel.mcp_outcomes import outcomes_by_path
from kdx_core.kernel.registry import RegisteredModule


def quiet_chassis(project_root: Path) -> Chassis:
    return Chassis.create(
        ChassisOptions(
            home=project_root,
            environ={},
            cli_overrides={"core.log.file_enabled": False, "core.ipc.enabled": False},
        )
    )


def handler(_request: Any) -> int:
    return 0


class Lines:
    """A logger that keeps its error lines."""

    def __init__(self) -> None:
        self.errors: list[str] = []

    def debug(self, message: str, **fields: Any) -> None:
        """Drop a debug line."""

    def error(self, message: str, **fields: Any) -> None:
        self.errors.append(message)


# -- outcome codes -------------------------------------------------------------------------


def test_a_shadowed_command_lends_no_outcome_codes_to_the_one_that_runs() -> None:
    served = CliCommand(name="sync", handler=handler)
    shadowed = CliCommand(name="sync", handler=handler, outcome_codes={30: "HELD"})
    assert outcomes_by_path([served, shadowed])["sync"] == {}

    def run(_path: str, _argv: list[str]) -> Any:
        return ("failed", {"exit_code": 30}, True)

    (tool,) = command_tools([served, shadowed], run)
    assert "results, not errors" not in tool.description
    assert tool.call({})[2] is True


@pytest.mark.parametrize("code", [1, 2, 3, 128, 130, 143, 255])
def test_outcome_codes_cannot_claim_the_chassis_own_failure_codes(code: int) -> None:
    with pytest.raises(ValueError, match="4-127"):
        CliCommand(name="sync", handler=handler, outcome_codes={code: "FINE"})


def test_outcome_codes_must_be_a_mapping() -> None:
    with pytest.raises(ValueError, match="mapping"):
        CliCommand(name="sync", handler=handler, outcome_codes=[(10, "NO_WORK")])  # type: ignore[arg-type]


def test_outcome_codes_are_kept_as_a_copy() -> None:
    codes = {10: "NO_WORK"}
    command = CliCommand(name="sync", handler=handler, outcome_codes=codes)
    codes[11] = "LATER"
    assert dict(command.outcome_codes) == {10: "NO_WORK"}


# -- diagnostics ---------------------------------------------------------------------------


class Declared(Module):
    """A module whose diagnostics hook returns whatever it is given."""

    name = "declared"
    description = "Returns a fixed diagnostics answer."
    version = "0.1.0"

    def __init__(self, answer: Any) -> None:
        super().__init__()
        self.answer = answer
        self.runs = 0

    def diagnostics(self) -> Any:
        self.runs += 1
        return self.answer() if callable(self.answer) else self.answer


def failing_generator() -> Iterator[DiagnosticCheck]:
    yield DiagnosticCheck("first", "fine", severity="info")
    raise OSError("the ledger is gone")


@pytest.mark.parametrize("answer", [failing_generator, 42])
def test_a_diagnostics_hook_that_breaks_while_iterated_reports_nothing(answer: Any) -> None:
    lines = Lines()
    assert collect_diagnostics(Declared(answer), "declared", lines) == ()
    assert lines.errors and "diagnostics" in lines.errors[0]


def test_a_broken_diagnostics_hook_is_read_once_and_never_breaks_a_status_read() -> None:
    module = Declared(failing_generator)
    record = RegisteredModule(spec=ModuleSpec(name="declared"), module=module)
    assert record.as_dict()["diagnostics"] == []
    assert record.as_dict()["diagnostics"] == []
    assert module.runs == 1


class Introspective(Module):
    """A module whose diagnostics read the module's own checks again."""

    name = "introspective"
    description = "Reads its own checks while they are collected."
    version = "0.1.0"

    def __init__(self) -> None:
        super().__init__()
        self.record: RegisteredModule | None = None
        self.seen: tuple[DiagnosticCheck, ...] | None = None

    def diagnostics(self) -> tuple[DiagnosticCheck, ...]:
        assert self.record is not None
        self.seen = self.record.checks
        return (DiagnosticCheck("self", "fine", severity="info"),)


def test_diagnostics_that_read_their_own_checks_do_not_hang() -> None:
    module = Introspective()
    record = RegisteredModule(spec=ModuleSpec(name="introspective"), module=module)
    module.record = record
    outcome: list[tuple[DiagnosticCheck, ...]] = []
    reader = threading.Thread(target=lambda: outcome.append(record.checks), daemon=True)
    reader.start()
    reader.join(timeout=5)
    assert not reader.is_alive(), "reading the checks hung"
    assert module.seen == ()
    assert [check.name for check in outcome[0]] == ["self"]


def test_a_slow_diagnostics_hook_does_not_block_forget() -> None:
    entered = threading.Event()
    release = threading.Event()

    class Slow(Module):
        name = "slow"
        description = "Waits inside its diagnostics."
        version = "0.1.0"

        def diagnostics(self) -> tuple[DiagnosticCheck, ...]:
            entered.set()
            release.wait(5)
            return ()

    cache = CheckCache()
    reader = threading.Thread(target=lambda: cache.read(Slow(), "slow"), daemon=True)
    reader.start()
    assert entered.wait(5)
    forgetter = threading.Thread(target=cache.forget, daemon=True)
    forgetter.start()
    forgetter.join(timeout=2)
    blocked = forgetter.is_alive()
    release.set()
    reader.join(timeout=5)
    assert not blocked, "forget() waited for a running diagnostics hook"


# -- stale diagnostics ---------------------------------------------------------------------


class Counting(Module):
    """A module whose diagnostics count their runs."""

    name = "counting"
    description = "Counts its diagnostics."
    version = "0.1.0"

    def __init__(self) -> None:
        super().__init__()
        self.runs = 0

    def diagnostics(self) -> tuple[DiagnosticCheck, ...]:
        self.runs += 1
        return (DiagnosticCheck("runs", str(self.runs), severity="info"),)


def test_collected_checks_go_stale_after_their_age() -> None:
    now = [100.0]
    cache = CheckCache(max_age=30.0, clock=lambda: now[0])
    module = Counting()
    assert cache.read(module, "counting")[0].message == "1"
    now[0] += 29.0
    assert cache.read(module, "counting")[0].message == "1"
    now[0] += 2.0
    assert cache.read(module, "counting")[0].message == "2"


def test_a_lifecycle_step_or_a_failure_forgets_the_checks(project_root: Path) -> None:
    chassis = quiet_chassis(project_root)
    module = Counting()
    chassis.registry.register(module, ModuleSpec(name="counting"))
    chassis.initialize()
    try:
        record = chassis.registry.require("counting")
        assert record.checks[0].message == "1"
        chassis.registry._run(record, "stop", module.stop)
        assert record.checks[0].message == "2"
        chassis.registry.mark_failed("counting", "the ticker parked")
        assert record.checks[0].message == "3"
    finally:
        chassis.shutdown()


def test_a_configuration_reload_forgets_every_module_s_checks(project_root: Path) -> None:
    chassis = quiet_chassis(project_root)
    module = Counting()
    chassis.registry.register(module, ModuleSpec(name="counting"))
    chassis.initialize()
    try:
        record = chassis.registry.require("counting")
        assert record.checks[0].message == "1"
        chassis.reload_config()
        assert record.checks[0].message == "2"
    finally:
        chassis.shutdown()
