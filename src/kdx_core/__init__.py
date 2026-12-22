"""kdx-core: a headless microkernel chassis for kdx projects.

The names in __all__ are the core API: module contract, declarative CLI contract,
layered configuration and schemas, event bus, chassis lifecycle, worker supervision,
the loopback control plane and its declarable routes. Additive changes are allowed
inside a major version; anything that breaks an import or a signature here moves it.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import (
        CORE_DEFAULTS,
        ConfigField,
        ConfigIssue,
        ConfigKind,
        ConfigSchema,
        ConfigSource,
        LayeredConfig,
        ScopedConfig,
        is_secret_key,
        redact_value,
    )
    from .constants import REDACTION, TAG_ASK, TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
    from .events import Event, EventBus, Subscription
    from .exceptions import (
        ChassisError,
        CliError,
        ConfigFileError,
        ConfigurationError,
        ConfigValueError,
        InstanceLockError,
        KdxError,
        LockTimeoutError,
        ModuleContractError,
        ModuleDiscoveryError,
        ModuleLifecycleError,
        PathDiscoveryError,
    )
    from .kernel.async_runtime import AsyncRuntime
    from .kernel.chassis import Chassis, ChassisOptions, ChassisState, stdin_is_tty
    from .kernel.cli_contract import (
        CliArgument,
        CliCommand,
        CliRequest,
        CliSurface,
        command_path,
    )
    from .kernel.context import CoreContext
    from .kernel.contract import (
        Module,
        ModuleProtocol,
        ModuleSpec,
        ModuleState,
        as_module,
        check_contract,
    )
    from .kernel.contracts import (
        ContractDrift,
        ContractReport,
        ContractRow,
        contract_rows,
        verify_contracts,
    )
    from .kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity
    from .kernel.instance_lock import InstanceLock, LockHolder
    from .kernel.ipc import (
        IpcDiscovery,
        IpcError,
        IpcFile,
        IpcOptions,
        IpcRequest,
        IpcResponse,
        IpcRoute,
        IpcServer,
        IpcStaticMount,
        guess_content_type,
    )
    from .kernel.limiter import LimiterBlocked, LimiterRegistry, RateLimiter
    from .kernel.locks import NamedLock, NamedLockRegistry
    from .kernel.process import ProcessError, ProcessResult, ProcessSupervisor
    from .kernel.project import ProjectIdentity, project_identity
    from .kernel.queue import JobQueue, PermanentJobError, QueueTask
    from .kernel.registry import ModuleRegistry
    from .kernel.scheduler import ScheduledTask, TaskScheduler
    from .kernel.scope import Disposables, ModuleScope
    from .kernel.supervision import WorkerRecord, WorkerSupervisor
    from .kernel.users import Caller, acting_as, current_caller
    from .logging import KdxLogger, LoggerFactory, build_logger
    from .paths import AppPaths
    from .version import CORE_API_VERSION, __version__

# Loaded on first use, so importing the package costs only what is asked for.
_LAZY = {
    "AppPaths": (".paths", "AppPaths"),
    "AsyncRuntime": (".kernel.async_runtime", "AsyncRuntime"),
    "CORE_API_VERSION": (".version", "CORE_API_VERSION"),
    "CORE_DEFAULTS": (".config", "CORE_DEFAULTS"),
    "Caller": (".kernel.users", "Caller"),
    "Chassis": (".kernel.chassis", "Chassis"),
    "ChassisError": (".exceptions", "ChassisError"),
    "ChassisOptions": (".kernel.chassis", "ChassisOptions"),
    "ChassisState": (".kernel.chassis", "ChassisState"),
    "CliArgument": (".kernel.cli_contract", "CliArgument"),
    "CliCommand": (".kernel.cli_contract", "CliCommand"),
    "CliError": (".exceptions", "CliError"),
    "CliRequest": (".kernel.cli_contract", "CliRequest"),
    "CliSurface": (".kernel.cli_contract", "CliSurface"),
    "ConfigField": (".config", "ConfigField"),
    "ConfigFileError": (".exceptions", "ConfigFileError"),
    "ConfigIssue": (".config", "ConfigIssue"),
    "ConfigKind": (".config", "ConfigKind"),
    "ConfigSchema": (".config", "ConfigSchema"),
    "ConfigSource": (".config", "ConfigSource"),
    "ConfigValueError": (".exceptions", "ConfigValueError"),
    "ConfigurationError": (".exceptions", "ConfigurationError"),
    "ContractDrift": (".kernel.contracts", "ContractDrift"),
    "ContractReport": (".kernel.contracts", "ContractReport"),
    "ContractRow": (".kernel.contracts", "ContractRow"),
    "CoreContext": (".kernel.context", "CoreContext"),
    "DiagnosticCheck": (".kernel.diagnostics", "DiagnosticCheck"),
    "DiagnosticSeverity": (".kernel.diagnostics", "DiagnosticSeverity"),
    "Disposables": (".kernel.scope", "Disposables"),
    "Event": (".events", "Event"),
    "EventBus": (".events", "EventBus"),
    "ExitCode": (".constants", "ExitCode"),
    "InstanceLock": (".kernel.instance_lock", "InstanceLock"),
    "InstanceLockError": (".exceptions", "InstanceLockError"),
    "IpcDiscovery": (".kernel.ipc", "IpcDiscovery"),
    "IpcError": (".kernel.ipc", "IpcError"),
    "IpcFile": (".kernel.ipc", "IpcFile"),
    "IpcOptions": (".kernel.ipc", "IpcOptions"),
    "IpcRequest": (".kernel.ipc", "IpcRequest"),
    "IpcResponse": (".kernel.ipc", "IpcResponse"),
    "IpcRoute": (".kernel.ipc", "IpcRoute"),
    "IpcServer": (".kernel.ipc", "IpcServer"),
    "IpcStaticMount": (".kernel.ipc", "IpcStaticMount"),
    "JobQueue": (".kernel.queue", "JobQueue"),
    "KdxError": (".exceptions", "KdxError"),
    "KdxLogger": (".logging", "KdxLogger"),
    "LayeredConfig": (".config", "LayeredConfig"),
    "LimiterBlocked": (".kernel.limiter", "LimiterBlocked"),
    "LimiterRegistry": (".kernel.limiter", "LimiterRegistry"),
    "LockHolder": (".kernel.instance_lock", "LockHolder"),
    "LockTimeoutError": (".exceptions", "LockTimeoutError"),
    "LoggerFactory": (".logging", "LoggerFactory"),
    "Module": (".kernel.contract", "Module"),
    "ModuleContractError": (".exceptions", "ModuleContractError"),
    "ModuleDiscoveryError": (".exceptions", "ModuleDiscoveryError"),
    "ModuleLifecycleError": (".exceptions", "ModuleLifecycleError"),
    "ModuleProtocol": (".kernel.contract", "ModuleProtocol"),
    "ModuleRegistry": (".kernel.registry", "ModuleRegistry"),
    "ModuleScope": (".kernel.scope", "ModuleScope"),
    "ModuleSpec": (".kernel.contract", "ModuleSpec"),
    "ModuleState": (".kernel.contract", "ModuleState"),
    "NamedLock": (".kernel.locks", "NamedLock"),
    "NamedLockRegistry": (".kernel.locks", "NamedLockRegistry"),
    "PathDiscoveryError": (".exceptions", "PathDiscoveryError"),
    "PermanentJobError": (".kernel.queue", "PermanentJobError"),
    "ProcessError": (".kernel.process", "ProcessError"),
    "ProcessResult": (".kernel.process", "ProcessResult"),
    "ProcessSupervisor": (".kernel.process", "ProcessSupervisor"),
    "ProjectIdentity": (".kernel.project", "ProjectIdentity"),
    "QueueTask": (".kernel.queue", "QueueTask"),
    "REDACTION": (".constants", "REDACTION"),
    "RateLimiter": (".kernel.limiter", "RateLimiter"),
    "ScheduledTask": (".kernel.scheduler", "ScheduledTask"),
    "ScopedConfig": (".config", "ScopedConfig"),
    "Subscription": (".events", "Subscription"),
    "TAG_ASK": (".constants", "TAG_ASK"),
    "TAG_ERROR": (".constants", "TAG_ERROR"),
    "TAG_NOTE": (".constants", "TAG_NOTE"),
    "TAG_OK": (".constants", "TAG_OK"),
    "TaskScheduler": (".kernel.scheduler", "TaskScheduler"),
    "WorkerRecord": (".kernel.supervision", "WorkerRecord"),
    "WorkerSupervisor": (".kernel.supervision", "WorkerSupervisor"),
    "__version__": (".version", "__version__"),
    "acting_as": (".kernel.users", "acting_as"),
    "as_module": (".kernel.contract", "as_module"),
    "build_logger": (".logging", "build_logger"),
    "check_contract": (".kernel.contract", "check_contract"),
    "command_path": (".kernel.cli_contract", "command_path"),
    "contract_rows": (".kernel.contracts", "contract_rows"),
    "current_caller": (".kernel.users", "current_caller"),
    "guess_content_type": (".kernel.ipc", "guess_content_type"),
    "is_secret_key": (".config", "is_secret_key"),
    "project_identity": (".kernel.project", "project_identity"),
    "redact_value": (".config", "redact_value"),
    "stdin_is_tty": (".kernel.chassis", "stdin_is_tty"),
    "verify_contracts": (".kernel.contracts", "verify_contracts"),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module, original = _LAZY[name]
    value = getattr(import_module(module, __name__), original)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_LAZY})


__all__ = [
    "CORE_API_VERSION",
    "CORE_DEFAULTS",
    "REDACTION",
    "TAG_ASK",
    "TAG_ERROR",
    "TAG_NOTE",
    "TAG_OK",
    "AppPaths",
    "AsyncRuntime",
    "Caller",
    "Chassis",
    "ChassisError",
    "ChassisOptions",
    "ChassisState",
    "CliArgument",
    "CliCommand",
    "CliError",
    "CliRequest",
    "CliSurface",
    "ConfigField",
    "ConfigFileError",
    "ConfigIssue",
    "ConfigKind",
    "ConfigSchema",
    "ConfigSource",
    "ConfigValueError",
    "ConfigurationError",
    "ContractDrift",
    "ContractReport",
    "ContractRow",
    "CoreContext",
    "DiagnosticCheck",
    "DiagnosticSeverity",
    "Disposables",
    "Event",
    "EventBus",
    "ExitCode",
    "InstanceLock",
    "InstanceLockError",
    "IpcDiscovery",
    "IpcError",
    "IpcFile",
    "IpcOptions",
    "IpcRequest",
    "IpcResponse",
    "IpcRoute",
    "IpcServer",
    "IpcStaticMount",
    "JobQueue",
    "KdxError",
    "KdxLogger",
    "LayeredConfig",
    "LimiterBlocked",
    "LimiterRegistry",
    "LockHolder",
    "LockTimeoutError",
    "LoggerFactory",
    "Module",
    "ModuleContractError",
    "ModuleDiscoveryError",
    "ModuleLifecycleError",
    "ModuleProtocol",
    "ModuleRegistry",
    "ModuleScope",
    "ModuleSpec",
    "ModuleState",
    "NamedLock",
    "NamedLockRegistry",
    "PathDiscoveryError",
    "PermanentJobError",
    "ProcessError",
    "ProcessResult",
    "ProcessSupervisor",
    "ProjectIdentity",
    "QueueTask",
    "RateLimiter",
    "ScheduledTask",
    "ScopedConfig",
    "Subscription",
    "TaskScheduler",
    "WorkerRecord",
    "WorkerSupervisor",
    "__version__",
    "acting_as",
    "as_module",
    "build_logger",
    "check_contract",
    "command_path",
    "contract_rows",
    "current_caller",
    "guess_content_type",
    "is_secret_key",
    "project_identity",
    "redact_value",
    "stdin_is_tty",
    "verify_contracts",
]
