"""The microkernel: contract, discovery, registry, context, signals, chassis."""

from __future__ import annotations

from importlib import import_module
from types import ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .async_runtime import AsyncRuntime
    from .chassis import Chassis, ChassisOptions, ChassisState
    from .cli_contract import CliArgument, CliCommand, CliRequest, CliSurface, command_path
    from .context import CoreContext
    from .contract import (
        Module,
        ModuleProtocol,
        ModuleSpec,
        ModuleState,
        as_module,
        check_contract,
        contract_help,
    )
    from .contracts import (
        ContractDrift,
        ContractReport,
        ContractRow,
        contract_rows,
        verify_contracts,
    )
    from .diagnostics import (
        DiagnosticCheck,
        DiagnosticSeverity,
        aggregate_diagnostics,
        diagnostic_check,
    )
    from .discovery import (
        DiscoveryCandidate,
        DiscoveryFailure,
        DiscoveryOptional,
        DiscoveryReport,
        ModuleDiscovery,
    )
    from .instance_lock import InstanceLock, LockHolder, pid_alive
    from .ipc import (
        IpcFile,
        IpcRequest,
        IpcResponse,
        IpcRoute,
        IpcStaticMount,
        guess_content_type,
    )
    from .locks import LockTimeoutError, NamedLock, NamedLockRegistry
    from .project import ProjectIdentity, project_identity
    from .registry import ModuleRegistry, RegisteredModule, call_with_timeout
    from .request_locale import accept_language, request_locale, translate
    from .scheduler import ScheduledTask, TaskScheduler
    from .signals import SignalCoordinator, signal_name
    from .supervision import WorkerRecord, WorkerSupervisor

# Loaded on first use, so importing the package costs only what is asked for.
_LAZY = {
    "AsyncRuntime": (".async_runtime", "AsyncRuntime"),
    "Chassis": (".chassis", "Chassis"),
    "ChassisOptions": (".chassis", "ChassisOptions"),
    "ChassisState": (".chassis", "ChassisState"),
    "CliArgument": (".cli_contract", "CliArgument"),
    "CliCommand": (".cli_contract", "CliCommand"),
    "CliRequest": (".cli_contract", "CliRequest"),
    "CliSurface": (".cli_contract", "CliSurface"),
    "ContractDrift": (".contracts", "ContractDrift"),
    "ContractReport": (".contracts", "ContractReport"),
    "ContractRow": (".contracts", "ContractRow"),
    "CoreContext": (".context", "CoreContext"),
    "DiagnosticCheck": (".diagnostics", "DiagnosticCheck"),
    "DiagnosticSeverity": (".diagnostics", "DiagnosticSeverity"),
    "DiscoveryCandidate": (".discovery", "DiscoveryCandidate"),
    "DiscoveryFailure": (".discovery", "DiscoveryFailure"),
    "DiscoveryOptional": (".discovery", "DiscoveryOptional"),
    "DiscoveryReport": (".discovery", "DiscoveryReport"),
    "InstanceLock": (".instance_lock", "InstanceLock"),
    "IpcFile": (".ipc", "IpcFile"),
    "IpcRequest": (".ipc", "IpcRequest"),
    "IpcResponse": (".ipc", "IpcResponse"),
    "IpcRoute": (".ipc", "IpcRoute"),
    "IpcStaticMount": (".ipc", "IpcStaticMount"),
    "LockHolder": (".instance_lock", "LockHolder"),
    "LockTimeoutError": (".locks", "LockTimeoutError"),
    "Module": (".contract", "Module"),
    "ModuleDiscovery": (".discovery", "ModuleDiscovery"),
    "ModuleProtocol": (".contract", "ModuleProtocol"),
    "ModuleRegistry": (".registry", "ModuleRegistry"),
    "ModuleSpec": (".contract", "ModuleSpec"),
    "ModuleState": (".contract", "ModuleState"),
    "NamedLock": (".locks", "NamedLock"),
    "NamedLockRegistry": (".locks", "NamedLockRegistry"),
    "ProjectIdentity": (".project", "ProjectIdentity"),
    "RegisteredModule": (".registry", "RegisteredModule"),
    "ScheduledTask": (".scheduler", "ScheduledTask"),
    "SignalCoordinator": (".signals", "SignalCoordinator"),
    "TaskScheduler": (".scheduler", "TaskScheduler"),
    "WorkerRecord": (".supervision", "WorkerRecord"),
    "WorkerSupervisor": (".supervision", "WorkerSupervisor"),
    "aggregate_diagnostics": (".diagnostics", "aggregate_diagnostics"),
    "as_module": (".contract", "as_module"),
    "call_with_timeout": (".registry", "call_with_timeout"),
    "accept_language": (".request_locale", "accept_language"),
    "request_locale": (".request_locale", "request_locale"),
    "translate": (".request_locale", "translate"),
    "check_contract": (".contract", "check_contract"),
    "command_path": (".cli_contract", "command_path"),
    "contract_help": (".contract", "contract_help"),
    "contract_rows": (".contracts", "contract_rows"),
    "diagnostic_check": (".diagnostics", "diagnostic_check"),
    "guess_content_type": (".ipc", "guess_content_type"),
    "pid_alive": (".instance_lock", "pid_alive"),
    "project_identity": (".project", "project_identity"),
    "signal_name": (".signals", "signal_name"),
    "verify_contracts": (".contracts", "verify_contracts"),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module, original = _LAZY[name]
    value = getattr(import_module(module, __name__), original)
    globals()[name] = value
    # importing a submodule binds it on the package; a lazy name equal to a submodule's own name
    # (``request_locale``) must not stay that module
    for key in _LAZY:
        if isinstance(globals().get(key), ModuleType):
            del globals()[key]
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_LAZY})


__all__ = [
    "AsyncRuntime",
    "Chassis",
    "ChassisOptions",
    "ChassisState",
    "CliArgument",
    "CliCommand",
    "CliRequest",
    "CliSurface",
    "ContractDrift",
    "ContractReport",
    "ContractRow",
    "CoreContext",
    "DiagnosticCheck",
    "DiagnosticSeverity",
    "DiscoveryCandidate",
    "DiscoveryFailure",
    "DiscoveryOptional",
    "DiscoveryReport",
    "InstanceLock",
    "IpcFile",
    "IpcRequest",
    "IpcResponse",
    "IpcRoute",
    "IpcStaticMount",
    "LockHolder",
    "LockTimeoutError",
    "Module",
    "ModuleDiscovery",
    "ModuleProtocol",
    "ModuleRegistry",
    "ModuleSpec",
    "ModuleState",
    "NamedLock",
    "NamedLockRegistry",
    "ProjectIdentity",
    "RegisteredModule",
    "ScheduledTask",
    "SignalCoordinator",
    "TaskScheduler",
    "WorkerRecord",
    "WorkerSupervisor",
    "accept_language",
    "aggregate_diagnostics",
    "as_module",
    "call_with_timeout",
    "check_contract",
    "command_path",
    "contract_help",
    "contract_rows",
    "diagnostic_check",
    "guess_content_type",
    "pid_alive",
    "project_identity",
    "request_locale",
    "signal_name",
    "translate",
    "verify_contracts",
]
