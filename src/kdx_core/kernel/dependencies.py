"""What 'depends_on' names and nobody provides: that module is not started."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from ..constants import TAG_ERROR
from ..exceptions import ConfigurationError, ModuleContractError
from .contract import ModuleState
from .diagnostics import DiagnosticCheck, DiagnosticSeverity, diagnostic_check

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .chassis import Chassis
    from .registry import RegisteredModule


def unmet(
    record: RegisteredModule, loaded: Mapping[str, RegisteredModule], wanted: ModuleState
) -> str | None:
    """Return why *record* must not enter its next phase: a dependency is not *wanted* yet.

    The load order puts every dependency first, so one that is still new belongs to a cycle.
    A dependency the project disabled on purpose does not hold the others back.
    """
    for name in record.spec.depends_on:
        other = loaded.get(name)
        if other is None:
            return f"it depends on {name!r}, which is not loaded"
        if other.state is ModuleState.NEW:
            return f"it depends on {name!r}, which depends on it as well"
        if other.state not in (wanted, ModuleState.DISABLED):
            return f"it depends on {name!r}, which is {other.state.value}"
    return None


def refuse(reason: str) -> None:
    """Fail the phase of a module whose dependency is missing."""
    raise ModuleContractError(reason)


def problems(chassis: Chassis) -> list[str]:
    """Return one sentence per unknown or cyclic dependency."""
    found = chassis.registry.dependency_report()
    texts = [f"module dependency {edge} names no loaded module" for edge in found["missing"]]
    return texts + [f"module dependency {edge} closes a cycle" for edge in found["cycles"]]


def dependency_checks(chassis: Chassis) -> list[DiagnosticCheck]:
    """Report them to 'kdx doctor' as errors: the module is not started."""
    return [
        diagnostic_check(
            name="depends-on",
            message=text,
            severity=DiagnosticSeverity.ERROR,
            hint="install or enable that module, or correct depends_on in kdx_module.toml",
            module="chassis",
        )
        for text in problems(chassis)
    ]


def gate(chassis: Chassis) -> None:
    """Refuse the boot over a discovery or dependency problem when strict_discovery is on.

    'core.modules.strict_discovery' is for a project where running on an untested chassis is
    worse than not running: a module that cannot be loaded, breaks the contract, or lacks a
    module it depends on is a defect in the pairing, not a detail to boot past. The refusal
    is one line, and its exit code is the configuration error a script can branch on.
    Inspection commands never call this, so 'kdx doctor' can report what is refused here.
    """
    if not chassis.config.get_bool("core.modules.strict_discovery", False):
        return
    found = [failure.describe() for failure in chassis.discovery.failures] + problems(chassis)
    if not found:
        return
    tail = f"; {len(found) - 1} more problem(s)" if len(found) > 1 else ""
    chassis.logger.error(f"{TAG_ERROR} strict discovery: {found[0]}{tail}")
    raise ConfigurationError(
        f"module discovery refused the boot: {found[0]}{tail}",
        hint="fix the module, or set core.modules.strict_discovery: false to boot without it",
    )
