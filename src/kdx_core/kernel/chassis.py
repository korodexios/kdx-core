"""The chassis: lifecycle coordinator wiring config, logging, bus, signals, modules."""

from __future__ import annotations

import argparse
import io
import os
import platform
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, NoReturn

from ..config.layered import LayeredConfig
from ..constants import (
    DOCTOR_SCHEMA_VERSION,
    PACKAGE_NAME,
    TAG_ERROR,
    TAG_NOTE,
    TAG_OK,
)
from ..events.bus import EventBus
from ..exceptions import ChassisError, ConfigurationError
from ..logging.engine import (
    KdxLogger,
    build_logger,
    close_logger,
    ensure_utf8_streams,
    resolve_level,
)
from ..logging.quiet import QUIET, console_level, end_quiet
from ..paths import AppPaths
from ..security.doctor import security_checks
from ..security.vault import note_problem
from ..version import CORE_API_VERSION, __version__, format_version
from .async_runtime import AsyncRuntime
from .audit import AUDIT_FILE_NAME, AuditLog, mask_argv
from .browser_features import requested
from .cli_contract import CliCommand, CliRequest, CliSurface, add_command_arguments, rpc_parse_error
from .cli_numbers import whole_number
from .console_access import command_refusal, may_know_job, reads_console
from .context import CoreContext
from .contracts import (
    ContractReport,
    ContractRow,
    contract_rows,
    dedupe_rows,
    verify_contracts,
)
from .diagnostics import (
    DiagnosticCheck,
    DiagnosticSeverity,
    aggregate_diagnostics,
    diagnostic_check,
)
from .discovery import DiscoveryReport, ModuleDiscovery
from .event_feed import event_route
from .i18n import build_i18n
from .instance_lock import InstanceLock
from .ipc import (
    DISCOVERY_NAME,
    IpcDiscovery,
    IpcError,
    IpcOptions,
    IpcRoute,
    IpcServer,
    IpcStaticMount,
    new_token,
    process_memory,
    start_hint,
)
from .jobs import Job, JobRegistry
from .limiter import LimiterRegistry
from .locks import NamedLock, NamedLockRegistry
from .process import ProcessSupervisor
from .project import ProjectIdentity, project_identity
from .registry import ModuleRegistry
from .reload import ipc_lists, reload_guarded, serve_reload_request, switch_config
from .rpc_output import capture_output, captured_text, run_handler
from .scheduler import TaskScheduler
from .shutdown import Budget
from .signals import SignalCoordinator, signal_name
from .supervision import WorkerRecord, WorkerSupervisor
from .typed_secrets import path_parts
from .users import USERS_FILE_NAME, UserStore, current_caller, role_rank, rpc_refusal

TLS_DIR_NAME = "tls"
TLS_CERT_NAME = "cert.pem"
TLS_KEY_NAME = "key.pem"
TICK_EVENT = "core.tick"
JOB_STARTED_EVENT = "core.job.started"
JOB_FINISHED_EVENT = "core.job.finished"
RELOAD_EVENT = "core.config.reloaded"
WORKER_LOST_EVENT = "core.worker.lost"
STATIC_DIR_PREFIXES = ("static", "ui", "assets")
"""Directory names a module conventionally ships; nothing here depends on them."""

_UNSET: Any = object()
"""Sentinel distinguishing 'key absent' from 'key set to None' in a reload diff."""


def _required_role(command: CliCommand) -> str:
    """Return the least role a remote caller needs for *command* on its own."""
    if command.role:
        return command.role
    return "admin" if command.danger else "operator"


def _checked_rpc_value(command: str, action: argparse.Action, value: Any) -> Any:
    """Return *value* as argparse would have produced it for *action*, or raise TypeError.

    None keeps the declared default's meaning. A flag wants a bool (a counter an int); a
    list-valued argument takes a list (or one scalar); every element is converted with
    the argument's own type and checked against its choices.
    """
    name = f"{command} {action.dest}"
    if value is None:
        return None
    if action.nargs == 0:
        if isinstance(action, argparse._CountAction):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} counts; send an integer, not {value!r}")
            return value
        if not isinstance(value, bool):
            raise TypeError(f"{name} is a flag; send true or false, not {value!r}")
        return value
    many = (
        isinstance(action, argparse._AppendAction)
        or action.nargs in ("*", "+", argparse.REMAINDER)
        or (isinstance(action.nargs, int) and action.nargs > 1)
    )
    if many:
        items = list(value) if isinstance(value, list | tuple) else [value]
        return [_checked_rpc_element(name, action, item) for item in items]
    return _checked_rpc_element(name, action, value)


def _checked_rpc_element(name: str, action: argparse.Action, value: Any) -> Any:
    if isinstance(value, Mapping | list | tuple | set):
        raise TypeError(f"{name} takes a single value, not {type(value).__name__}")
    convert = action.type if callable(action.type) else str
    if isinstance(value, bool) and convert is not bool:
        raise TypeError(f"{name} takes a value, not {value!r}")
    if convert is whole_number and isinstance(value, float):
        if not value.is_integer():
            raise TypeError(f"{name} takes an integer, not {value!r}")
        value = int(value)
    try:
        value = convert(str(value))
    except (TypeError, ValueError, argparse.ArgumentTypeError) as exc:
        raise TypeError(f"{name}: invalid value {value!r} ({exc})") from exc
    if action.choices is not None and value not in action.choices:
        options = ", ".join(repr(choice) for choice in action.choices)
        raise TypeError(f"{name}: invalid choice {value!r} (choose from {options})")
    return value


class _RpcArgumentError(Exception):
    """argparse's complaint about delegated tokens, raised instead of exiting."""


class _RpcArgumentParser(argparse.ArgumentParser):
    """Parses delegated tokens without writing usage to the daemon's stderr or exiting.

    A caller over RPC is not at the daemon's console, so the reason a token did not
    parse ("argument --section: invalid choice: 'x'") belongs in the reply.
    """

    def error(self, message: str) -> NoReturn:
        raise _RpcArgumentError(message)


class ChassisState(Enum):
    """Lifecycle states of the chassis process itself."""

    NEW = "new"
    PREPARED = "prepared"
    INITIALIZED = "initialized"
    RUNNING = "running"
    STOPPED = "stopped"
    FAILED = "failed"


_CONFIG_WARNING_LIMIT = 4
"""Warnings logged at boot before the rest is folded into one summary line."""


def _advice(hint: str) -> str:
    """Return the parenthetical hint shown next to an unknown configuration key."""
    if not hint:
        return ""
    if hint.startswith("core."):
        return f" (did you mean {hint}?)"
    return f" (module {hint.partition('.')[2]} is discovered)"


@dataclass(slots=True)
class ChassisOptions:
    """Everything the chassis accepts from the caller before booting."""

    home: Path | None = None
    config_file: Path | None = None
    env_file: Path | None = None
    environ: Mapping[str, str] | None = None
    cli_overrides: dict[str, Any] = field(default_factory=dict)
    extra_module_dirs: Sequence[Path] = ()
    install_signals: bool = True
    utf8_streams: bool = True
    config: LayeredConfig | None = None
    instance_lock: bool | None = None
    asyncio_enabled: bool | None = None
    supervision: bool | None = None
    scheduler: bool | None = None
    project_contracts: Sequence[ContractRow] = ()


@dataclass(slots=True)
class Chassis:
    """The headless core: owns config, logging, bus, signals, and the registry."""

    context: CoreContext
    registry: ModuleRegistry
    signals: SignalCoordinator
    logger: KdxLogger
    config: LayeredConfig
    paths: AppPaths
    bus: EventBus
    discovery: DiscoveryReport
    state: ChassisState = ChassisState.NEW
    started_at: float = field(default_factory=time.time)
    ipc: IpcServer | None = None
    async_runtime: AsyncRuntime | None = None
    supervisor: WorkerSupervisor | None = None
    instance_lock: InstanceLock | None = None
    ipc_routes: tuple[IpcRoute, ...] = ()
    ipc_static: tuple[IpcStaticMount, ...] = ()
    locks: NamedLockRegistry | None = None
    scheduler: TaskScheduler | None = None
    cli_overrides: dict[str, Any] = field(default_factory=dict)
    instance_lock_enabled: bool | None = None
    reloads: int = 0
    reserved_cli: frozenset[str] = frozenset()
    """Top-level verbs the chassis owns; a module that claims one is a collision."""
    last_reload: dict[str, Any] | None = None
    project: ProjectIdentity | None = None
    """The one triple the chassis reports for the project it hosts."""
    project_contracts: tuple[ContractRow, ...] = ()
    """Rows the embedding project declared, beside its modules' own."""
    jobs: JobRegistry = field(default_factory=JobRegistry)
    """Delegated commands running in the background ('background': true over RPC)."""
    users: UserStore | None = None
    """Named users and roles, '<durable_dir>/users.json'; managed with 'kdx users'."""
    audit: AuditLog | None = None
    """Who acted over the control plane, '<durable_dir>/audit.jsonl'."""
    environ: Mapping[str, str] | None = None
    """The environment the chassis booted from; a reload reads the same one."""

    @classmethod
    def create(cls, options: ChassisOptions | None = None) -> Chassis:
        """Boot the chassis: paths, config, logging, bus, discovery, registration."""
        options = options or ChassisOptions()
        environ = options.environ if options.environ is not None else os.environ

        paths = AppPaths.discover(
            root=str(options.home) if options.home else None,
            environ=environ,
            config_file=str(options.config_file) if options.config_file else None,
            env_file=str(options.env_file) if options.env_file else None,
            extra_module_dirs=tuple(options.extra_module_dirs),
        )
        config = (
            options.config
            if options.config is not None
            else LayeredConfig.load(
                config_file=paths.config_file,
                local_config_file=paths.local_config_file,
                env_file=paths.env_file,
                environ=environ,
                cli_overrides=options.cli_overrides,
                runtime_defaults={"core.home": str(paths.root)},
            )
        )
        paths = (
            paths.with_state_dir(config.get_str("core.paths.state_dir"))
            .with_data_dir(config.get_str("core.paths.data_dir"))
            .with_durable_dir(config.get_str("core.paths.durable_dir"))
            .with_log_dir(config.get("core.log.dir"))
            .with_extra_module_dirs(
                [str(item) for item in config.get_list("core.modules.extra_paths")]
            )
        )
        paths.ensure_directories()
        if config.get_bool("core.cli.interactive", True) and not stdin_is_tty():
            config = config.with_cli_overrides({"core.cli.interactive": False})

        _root_logger, factory = build_logger(config, paths)
        log = factory.get("chassis")
        if options.utf8_streams:
            log.debug("stream encodings ready", **ensure_utf8_streams())
        bus = EventBus(logger=log)
        supervisor = WorkerSupervisor(
            logger=log.child("supervision"),
            enabled=options.supervision
            if options.supervision is not None
            else config.get_bool("core.supervision.enabled", True),
        )
        async_enabled = (
            options.asyncio_enabled
            if options.asyncio_enabled is not None
            else config.get_bool("core.async.enabled", False)
        )
        locks = NamedLockRegistry(
            paths.locks_dir,
            logger=log.child("locks"),
        )
        scheduler_enabled = (
            options.scheduler
            if options.scheduler is not None
            else config.get_bool("core.scheduler.enabled", True)
        )
        scheduler = TaskScheduler(
            logger=log.child("scheduler"),
            bus=bus,
            enabled=scheduler_enabled,
        )
        async_runtime: AsyncRuntime | None = None
        if async_enabled:
            async_runtime = AsyncRuntime(
                logger=log.child("async"),
                shutdown_timeout=config.get_float("core.async.shutdown_timeout", 2.0) or 2.0,
            )
        context = CoreContext(
            config=config,
            paths=paths,
            logs=factory,
            bus=bus,
            app_name=config.get_str("core.name", "kdx"),
            async_runtime=async_runtime,
            supervisor=supervisor,
            scheduler=scheduler,
            limiters=LimiterRegistry(
                paths.durable_dir / "limiters", logger=log.child("limiter"), bus=bus
            ),
            processes=ProcessSupervisor(logger=log.child("process"), bus=bus),
            i18n=build_i18n(config.get_str("core.locale", "en")),
        )
        registry = ModuleRegistry(log.child("registry"), bus=bus)
        context.registry = registry

        discovery = ModuleDiscovery(
            paths,
            config=config,
            enabled=config.get_list("core.modules.enabled"),
            disabled=config.get_list("core.modules.disabled"),
            autodiscover=config.get_bool("core.modules.autodiscover", True),
            logger=log.child("discovery"),
        ).scan()
        registry.register_discovered(discovery)
        unknown = config.unknown_keys(registry.names())
        for key, hint in unknown[:_CONFIG_WARNING_LIMIT]:
            log.warning(f"{TAG_NOTE} unknown configuration key {key}{_advice(hint)}")
        if len(unknown) > _CONFIG_WARNING_LIMIT:
            extra = ", ".join(key for key, _ in unknown[_CONFIG_WARNING_LIMIT:])
            log.warning(f"{TAG_NOTE} more unknown configuration keys: {extra}")

        signals = SignalCoordinator(log.child("signals"))
        if options.install_signals:
            signals.install()

        log.child(QUIET).info(
            f"{TAG_OK} chassis prepared",
            modules=len(registry.names()),
            ready=len(discovery.candidates),
            failed=len(discovery.failures),
            config_file=str(paths.config_file or "(defaults only)"),
        )
        for failure in discovery.failures:
            log.warning(f"{TAG_ERROR} {failure.describe()}")
        for optional in discovery.optional:
            log.info(f"{TAG_NOTE} {optional.describe()}")
        if discovery.skipped:
            named = ", ".join(
                f"{name} ({reason})" for name, reason in discovery.skipped[:_CONFIG_WARNING_LIMIT]
            )
            unlisted = len(discovery.skipped) - _CONFIG_WARNING_LIMIT
            if unlisted > 0:
                named += f", +{unlisted} more"
            log.info(f"{TAG_NOTE} modules skipped: {named}")
        config.declare_sentinels(registry.schema_sentinels())
        identity = project_identity(config, home=paths.root)
        project_rows = dedupe_rows(contract_rows(options.project_contracts))
        chassis = cls(
            context=context,
            registry=registry,
            signals=signals,
            logger=log,
            config=config,
            paths=paths,
            bus=bus,
            discovery=discovery,
            state=ChassisState.PREPARED,
            async_runtime=async_runtime,
            supervisor=supervisor,
            locks=locks,
            scheduler=scheduler,
            cli_overrides=dict(options.cli_overrides),
            instance_lock_enabled=options.instance_lock,
            project=identity,
            project_contracts=project_rows,
            users=UserStore(Path(paths.durable_dir) / USERS_FILE_NAME),
            audit=AuditLog(Path(paths.durable_dir) / AUDIT_FILE_NAME),
            environ=environ,
        )
        context.chassis = chassis
        return chassis

    def ensure_initialized(self) -> Chassis:
        """Initialize module hooks once; a no-op when already initialized or running."""
        if self.state in (ChassisState.PREPARED, ChassisState.NEW):
            self.initialize()
        return self

    def initialize(self) -> Chassis:
        """Run module init hooks, collect their commands, mark the chassis initialized.

        Collecting the declarative command tree here - into a headless surface - is what
        lets an embedded daemon dispatch `POST /api/v1/rpc` without the CLI ever being
        imported. A later `collect_cli(argparse_surface)` replays the same commands.
        """
        self._require_state(ChassisState.PREPARED, ChassisState.NEW)
        self.registry.initialize_all(self.context)
        self.registry.collect_headless()
        self.state = ChassisState.FAILED if self._failed_modules() else ChassisState.INITIALIZED
        self.bus.publish("core.initialized", {"modules": len(self.registry)}, source="chassis")
        return self

    def _refuse_strict_discovery(self) -> None:
        """Refuse the boot when discovery failed and the consumer asked it to.

        'core.modules.strict_discovery' is the gate a project sets when running on an
        untested chassis is worse than not running: a module that declares a
        'requires_core' this chassis cannot satisfy, fails to import, breaks the
        contract, or ships an unreadable manifest is a defect in the pairing, not a
        detail to log and boot past. The refusal is one line naming the module and
        what it required, and the exit code is the configuration error a deployment
        script can branch on. Inspection commands never call this, so 'kdx doctor'
        and 'kdx status' stay able to report the refusal instead of hiding it.
        """
        if not self.config.get_bool("core.modules.strict_discovery", False):
            return
        failures = self.discovery.failures
        if not failures:
            return
        detail = failures[0].describe()
        remaining = len(failures) - 1
        tail = f"; {remaining} more discovery failure(s)" if remaining else ""
        self.logger.error(f"{TAG_ERROR} strict discovery: {detail}{tail}")
        raise ConfigurationError(
            f"module discovery refused the boot: {detail}{tail}",
            hint="fix the module, or set core.modules.strict_discovery: false to boot without it",
        )

    def start(self, *, ipc: bool | None = None) -> Chassis:
        """Run module start hooks, open the control plane, and enter the running state."""
        allowed = (ChassisState.INITIALIZED, ChassisState.PREPARED, ChassisState.FAILED)
        if self.state not in allowed:
            raise ChassisError(
                f"cannot start a chassis in state {self.state.value}",
                hint="Call initialize() before start().",
            )
        end_quiet(self.context.logs.root_logger)  # a daemon keeps its console
        self._refuse_strict_discovery()
        self.ensure_initialized()
        self._acquire_instance_lock()
        note_problem(self.config, self.logger)
        if (runtime := self.async_runtime) is not None:
            runtime.start()
        self.registry.start_all(lambda: self.signals.shutdown_requested)
        self._watch_module_workers()
        self.ipc_routes = tuple(self.registry.ipc_routes())
        self.ipc_static = tuple(self.registry.static_dirs())
        self.start_scheduler()
        self.state = ChassisState.RUNNING
        self.started_at = time.time()
        started = {"modules": len(self.registry), "version": __version__}
        self.bus.publish("core.started", started, source="chassis")
        self.start_ipc(enabled=ipc)
        self.logger.info(
            f"{TAG_OK} chassis started",
            modules=len(self.registry),
            config_file=str(self.paths.config_file or "(defaults only)"),
        )
        return self

    def start_ipc(self, *, enabled: bool | None = None) -> Chassis:
        """Open the loopback control plane; a busy port never breaks the boot."""
        if self.ipc is not None and self.ipc.running:
            return self
        allowed = (ChassisState.RUNNING, ChassisState.INITIALIZED, ChassisState.PREPARED)
        if self.state not in allowed:
            return self
        wanted = (
            self.config.get_bool("core.ipc.enabled", True) if enabled is None else bool(enabled)
        )
        if not wanted:
            self.ipc = None
            return self
        static_token = str(self.config.get("core.ipc.token", "") or "").strip()
        options = IpcOptions(
            host=self.config.get_str("core.ipc.host", "127.0.0.1"),
            port=int(self.config.get_int("core.ipc.port", 18123)),
            discovery_path=self.paths.state_dir / DISCOVERY_NAME,
            token=static_token or new_token(),
            token_source="static" if static_token else "ephemeral",
            auth=self.config.get_bool("core.ipc.auth", True),
            allow_anonymous_shutdown=self.config.get_bool(
                "core.ipc.allow_anonymous_shutdown", False
            ),
            **ipc_lists(self.config),
            cookie_auth=self.config.get_bool("core.ipc.ui_token_cookie", True),
            tls_cert=self.tls_files()[0],
            tls_key=self.tls_files()[1],
        )
        modules_routes = self.ipc_routes if self.config.get_bool("core.ipc.routes", True) else []
        routes = [event_route(self), *modules_routes]
        statics = list(self.ipc_static) if self.config.get_bool("core.ipc.static", True) else []
        rpc_enabled = self.config.get_bool("core.ipc.rpc", True)
        server = IpcServer(
            status_fn=self.health_report,
            shutdown_fn=self.signals.request_clean_stop,
            state_fn=lambda: self.state.value,
            options=options,
            logger=self.logger.child("ipc"),
            routes=routes,
            static_dirs=statics,
            rpc_fn=self.dispatch_rpc if rpc_enabled else None,
            reload_fn=lambda: reload_guarded(self),
            submit_fn=self.submit_job if rpc_enabled else None,
            jobs_fn=self.job_report if rpc_enabled else None,
            cancel_fn=self.cancel_job if rpc_enabled else None,
            users=self.users,
            audit=self.audit,
        )
        try:
            server.start()
        except (OSError, IpcError) as exc:
            self.logger.warning(
                f"{TAG_ERROR} ipc control plane unavailable: {exc}",
                hint=getattr(exc, "hint", None) or start_hint(exc),
            )
            return self
        self.ipc = server
        server.browser_features = requested(self.registry)  # modules' [ui] permissions
        if server.lan_accessible:
            self.logger.info(
                f"{TAG_NOTE} control plane listening on {options.host} (LAN accessible)",
                auth=options.auth,
                token_source=options.token_source,
            )
            if not options.allowed_hosts:
                self.logger.warning(
                    f"{TAG_NOTE} core.ipc.allowed_hosts is empty: a LAN control plane "
                    "answers IP addresses and this machine's own names only",
                    hint="list any other DNS name clients dial, e.g. [nas.lan, box.tailnet.ts.net]",
                )
        self.bus.publish(
            "core.ipc.started",
            {
                "host": options.host,
                **server.ports(),
                "auth": options.auth,
                "token_source": options.token_source,
                "lan_accessible": server.lan_accessible,
                "routes": [route.path for route in server.module_routes()],
                "static": [mount.prefix for mount in server.static_mounts()],
            },
            source="chassis",
        )
        return self

    def stop_ipc(self, timeout: float | None = None) -> Chassis:
        """Close the control plane and remove its discovery file."""
        server = self.ipc
        self.ipc = None
        if server is None:
            return self
        limit = (
            self.config.get_float("core.lifecycle.stop_timeout", 5.0)
            if timeout is None
            else timeout
        )
        server.stop(timeout=limit)
        self.bus.publish(
            "core.ipc.stopped", {"requests": server.as_dict()["requests"]}, source="chassis"
        )
        return self

    def run_forever(self, duration: float | None = None) -> int:
        """Tick until a signal arrives or *duration* seconds elapse."""
        if self.state is not ChassisState.RUNNING:
            raise ChassisError(
                "the chassis is not running",
                hint="Call start() before run_forever().",
            )
        interval = self.config.get_float("core.lifecycle.tick_interval", 1.0)
        # A duration is elapsed time, not a wall-clock moment: the deadline rides
        # the monotonic clock so an NTP step or an operator date change cannot
        # shorten or stretch the run.
        deadline = (time.monotonic() + duration) if duration is not None else None
        ticks = 0
        while not self.signals.shutdown_requested:
            remaining = (deadline - time.monotonic()) if deadline is not None else None
            if remaining is not None and remaining <= 0:
                break
            ticks += 1
            self.bus.publish(
                TICK_EVENT,
                {"tick": ticks, "uptime": round(self.context.uptime(), 3)},
                source="chassis",
            )
            self._serve_reload_request()
            self._run_due_tasks()
            self.supervise()
            wait_for = interval if remaining is None else min(interval, remaining)
            self.signals.wait(max(0.001, wait_for))
        self.logger.debug("tick loop finished", ticks=ticks)
        return int(self.exit_code)

    def _acquire_instance_lock(self) -> InstanceLock | None:
        """Claim this root's single-instance lock before any module starts.

        A second daemon on the same root would share the state directory and,
        worse, bind a fallback port while the operator believes it took the
        configured one. The lock is therefore claimed here, not at boot, so only
        a daemon that intends to run pays for it.
        """
        if self.instance_lock is not None:
            return self.instance_lock
        if not self._instance_lock_wanted():
            return None
        lock = InstanceLock(
            self.paths.lock_file,
            metadata={
                "label": self.config.get_str("core.name", "kdx") or "chassis",
                "started_at": self.started_at,
            },
            logger=self.logger,
        )
        lock.acquire()
        self.instance_lock = lock
        return lock

    def _daemon_endpoint(self) -> str | None:
        """Return the endpoint a live daemon published, when one answers."""
        discovery = IpcDiscovery.load(self.paths.state_dir / DISCOVERY_NAME)
        if discovery is None or not discovery.is_process_alive():
            return None
        return str(discovery.base_url())

    def _lock_holder(self) -> dict[str, Any] | None:
        """Return who owns the instance lock, when the chassis can see one."""
        lock = self.instance_lock
        if lock is None:
            return None
        holder = lock.holder()
        return holder.as_dict() if holder is not None else None

    def _instance_lock_wanted(self) -> bool:
        """Return whether this chassis should claim the single-instance lock.

        The caller's explicit say-so (kdx --no-instance-lock, ChassisOptions)
        outranks the configuration key, which stays the default for daemons.
        """
        if self.instance_lock_enabled is not None:
            return bool(self.instance_lock_enabled)
        return bool(self.config.get_bool("core.instance.lock", True))

    def start_scheduler(self, *, threaded: bool | None = None) -> Chassis:
        """Open the periodic task scheduler; a no-op when it is disabled or absent."""
        scheduler = self.scheduler
        if scheduler is None:
            return self
        wants_thread = (
            threaded
            if threaded is not None
            else self.config.get_bool("core.scheduler.threaded", False)
        )
        scheduler.start(threaded=bool(wants_thread))
        return self

    def stop_scheduler(self, timeout: float | None = None) -> Chassis:
        """Stop the scheduler inside the caller's budget; tasks never outlive stop."""
        scheduler = self.scheduler
        if scheduler is not None:
            scheduler.stop(timeout)
        return self

    def _run_due_tasks(self) -> list[str]:
        """Run the periodic tasks that came due on this tick; never raise."""
        scheduler = self.scheduler
        if scheduler is None:
            return []
        try:
            return scheduler.run_due()
        except Exception as exc:  # a task bug must never end the tick loop
            self.logger.warning(
                f"{TAG_ERROR} scheduled task loop failed: {type(exc).__name__}: {exc}"
            )
            return []

    def acquire_lock(
        self,
        name: str,
        *,
        timeout: float | None = 0.0,
        blocking: bool = True,
        metadata: Mapping[str, Any] | None = None,
    ) -> NamedLock:
        """Take a named advisory lock; raise LockTimeoutError when it stays busy."""
        registry = self.locks
        if registry is None:
            return self.paths.lock(name, timeout=timeout, blocking=blocking, metadata=metadata)
        return registry.acquire(name, timeout=timeout, blocking=blocking, metadata=metadata)

    def release_lock(self, name: str) -> bool:
        """Release named lock *name*; False when this chassis never held it."""
        registry = self.locks
        return bool(registry.release(name)) if registry is not None else False

    def named_lock(self, name: str) -> NamedLock | None:
        """Return the handle this chassis holds for *name*, or None."""
        registry = self.locks
        return registry.get(name) if registry is not None else None

    def lock(
        self,
        name: str,
        *,
        timeout: float | None = 0.0,
        blocking: bool = True,
        metadata: Mapping[str, Any] | None = None,
    ) -> Any:
        """Return a context manager holding named lock *name* for the block."""
        registry = self.locks
        if registry is None:
            raise ChassisError(
                "this chassis has no named lock registry",
                hint="boot with Chassis.create(); a bare Chassis(...) has no state directory.",
            )
        return registry.hold(name, timeout=timeout, blocking=blocking, metadata=metadata)

    def register_static_dir(
        self,
        route_prefix: str,
        directory: str | Path,
        **kwargs: Any,
    ) -> IpcStaticMount:
        """Serve *directory* under *route_prefix* on the control plane.

        Registration works before and after the listener is up, exactly like a
        route: the mount is kept in the chassis list and published on the live
        server when one runs.
        """
        mount = IpcStaticMount.create(route_prefix, directory, **kwargs)
        kept = tuple(item for item in self.ipc_static if item.prefix != mount.prefix)
        self.ipc_static = (*kept, mount)
        server = self.ipc
        if server is not None and server.running:
            server.add_static_dir(mount)
        return mount

    def unregister_static_dir(self, route_prefix: str) -> bool:
        """Withdraw a static mount by prefix; return whether one was registered."""
        clean = str(route_prefix).rstrip("/")
        existed = any(item.prefix == clean for item in self.ipc_static)
        self.ipc_static = tuple(item for item in self.ipc_static if item.prefix != clean)
        server = self.ipc
        if server is not None and server.running:
            server.unregister_static_dir(clean)
        return existed

    def static_mounts(self) -> tuple[IpcStaticMount, ...]:
        """Return the static directories published on the control plane."""
        return tuple(self.ipc_static)

    def _release_instance_lock(self) -> None:
        """Give up the single-instance lock so the next start can boot."""
        lock = self.instance_lock
        self.instance_lock = None
        if lock is not None:
            lock.release()

    def _release_named_locks(self) -> None:
        """Release every named lock this process held; shutdown leaves nothing behind."""
        registry = self.locks
        if registry is None:
            return
        released = registry.release_all()
        if released:
            self.logger.debug("named locks released", count=released)

    def _watch_module_workers(self) -> None:
        """Register the workers each module reports so supervision can see them die."""
        supervisor = self.supervisor
        if supervisor is None:
            return
        for module_name, workers in self.registry.declared_workers().items():
            for name, thread in workers:
                supervisor.watch(module_name, thread, name=name)

    def supervise(self) -> list[WorkerRecord]:
        """Check watched workers; a dead one moves its module to FAILED."""
        supervisor = self.supervisor
        if supervisor is None:
            return []
        dead = supervisor.check()
        for record in dead:
            self.registry.mark_failed(record.module, f"worker {record.name} stopped unexpectedly")
            self.bus.publish(
                WORKER_LOST_EVENT,
                {
                    "module": record.module,
                    "worker": record.name,
                    "thread": record.thread.name,
                },
                source="chassis",
            )
        return dead

    def _serve_reload_request(self) -> dict[str, Any] | None:
        """Serve a pending SIGHUP or IPC reload request; None when none is pending."""
        return serve_reload_request(self)

    def reload_config(self) -> dict[str, Any]:
        """Re-read the configuration layers while the daemon keeps running.

        The layers are rebuilt from the same sources with the same CLI overrides,
        the diff is announced on the bus as core.config.reloaded, and each module
        gets its scoped view through the optional on_config_reload hook. Path
        roles and the log file location are boot-time decisions: moving them
        means a restart.
        """
        previous = self.config.as_dict()
        reloaded = LayeredConfig.load(
            config_file=self.paths.config_file,
            local_config_file=self.paths.local_config_file,
            env_file=self.paths.env_file,
            environ=self.environ if self.environ is not None else os.environ,
            cli_overrides=dict(self.cli_overrides),
            runtime_defaults={"core.home": str(self.paths.root)},
        )
        if reloaded.get_bool("core.cli.interactive", True) and not stdin_is_tty():
            reloaded = reloaded.with_cli_overrides({"core.cli.interactive": False})
        current = reloaded.as_dict()
        changed = sorted(
            key
            for key in set(previous) | set(current)
            if previous.get(key, _UNSET) != current.get(key, _UNSET)
        )
        summary = dict(switch_config(self, reloaded, changed))  # check, switch, notify
        summary["changed"] = list(changed)
        self.bus.publish(RELOAD_EVENT, summary, source="chassis")
        self.logger.info(
            f"{TAG_NOTE} configuration reloaded ({len(changed)} keys changed)",
            reloads=self.reloads,
            changed=changed[:_CONFIG_WARNING_LIMIT],
        )
        return summary

    def _apply_log_level(self, level: str) -> None:
        """Move the live logging pipeline to *level* without rebuilding handlers."""
        resolved = resolve_level(level)
        root = self.context.logs.root_logger
        root.setLevel(resolved)
        for handler in root.handlers:
            handler.setLevel(console_level(handler, resolved))

    def register_ipc_route(self, route: IpcRoute) -> bool:
        """Publish *route* on the control plane, before or after it is listening.

        A module may register early (in init) or late (on demand); either way the
        route ends up in the chassis list and on the live listener when one runs.
        """
        kept = tuple(item for item in self.ipc_routes if item.path != route.path)
        self.ipc_routes = (*kept, route)
        server = self.ipc
        if server is not None and server.running:
            server.add_route(route)
        return True

    def unregister_ipc_route(self, path: str) -> bool:
        """Withdraw a route by path; return whether one was registered."""
        existed = any(route.path == path for route in self.ipc_routes)
        self.ipc_routes = tuple(route for route in self.ipc_routes if route.path != path)
        server = self.ipc
        if server is not None and server.running:
            server.remove_route(path)
        return existed

    def dispatch_rpc(self, command: str, args: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Run one registered module command here: the one-shot delegation path.

        A module CLI command that finds a live daemon can forward its execution
        instead of booting a chassis of its own. The daemon runs the real handler,
        so the client gets the same exit code, what the command wrote to stdout, and
        the module's health snapshot. A delegated command never prompts: the daemon's
        keyboard is not the caller's.
        """
        return self.prepare_rpc(command, args)()

    def tls_files(self) -> tuple[Path | None, Path | None]:
        """Return the (certificate, key) the control plane serves, or (None, None).

        'core.ipc.tls: true' alone is enough: the pair 'kdx tls init' writes under
        '<state_dir>/tls/' is used unless core.ipc.tls_cert / tls_key name other files.
        A relative path is read against the project root.
        """
        if not self.config.get_bool("core.ipc.tls", False):
            return None, None
        tls_dir = self.paths.state_dir / TLS_DIR_NAME
        cert_text = str(self.config.get("core.ipc.tls_cert", "") or "").strip()
        key_text = str(self.config.get("core.ipc.tls_key", "") or "").strip()
        cert = Path(cert_text) if cert_text else tls_dir / TLS_CERT_NAME
        key = Path(key_text) if key_text else tls_dir / TLS_KEY_NAME
        root = self.paths.root
        return (
            cert if cert.is_absolute() else root / cert,
            key if key.is_absolute() else root / key,
        )

    def submit_job(self, command: str, args: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Start one delegated command in the background; return the job without output.

        The bus hears 'core.job.started' and 'core.job.finished', so a dashboard or a
        module can follow jobs without polling the control plane. A job is named by the
        command path it resolved to ('backup run'), not by the words it was sent as.
        """
        caller = current_caller()

        def prepare(job: Job) -> Callable[[], dict[str, Any]]:
            call = self.prepare_rpc(command, args, buffer=job.buffer, cancel=job.cancel, job=job)

            def finished(outcome: str, payload: dict[str, Any]) -> None:
                if self.audit is not None:
                    self.audit.record("job", caller=caller, outcome=outcome, command=job.command)
                self.bus.publish(
                    JOB_FINISHED_EVENT,
                    {
                        "id": job.id,
                        "command": job.command,
                        "cancelled": job.cancel.is_set(),
                        **payload,
                    },
                    source="chassis",
                )

            def run() -> dict[str, Any]:
                try:
                    result = call()
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"
                    finished(f"failed: {error}", {"ok": False, "error": error})
                    raise
                exit_code = result.get("exit_code")
                finished(
                    f"{'cancelled' if job.cancel.is_set() else 'finished'} exit {exit_code}",
                    {"ok": int(exit_code or 0) == 0, "exit_code": exit_code},
                )
                return result

            return run

        job = self.jobs.submit(
            command,
            prepare,
            caller=caller,
            on_start=lambda started: self.bus.publish(
                JOB_STARTED_EVENT,
                {"id": started.id, "command": started.command},
                source="chassis",
            ),
        )
        return job.as_dict(output=False)

    def cancel_job(self, job_id: str) -> dict[str, Any] | None:
        """Ask a job to stop; None when unknown. Only its owner or an admin may ask."""
        job = self.jobs.get(job_id)
        if job is None or not may_know_job(job, self.config):
            return None
        caller = current_caller()
        if caller is not None and not caller.full_admin and not job.owned_by(caller):
            raise PermissionError(
                f"{job_id} was started by {job.user or 'the daemon'}; only they or an "
                "admin may cancel it"
            )
        cancelled = self.jobs.cancel(job_id)
        if self.audit is not None:
            self.audit.record("cancel", caller=caller, outcome=job.state, command=job.command)
        return None if cancelled is None else cancelled.as_dict(output=False)

    def job_report(self, job_id: str = "") -> Any:
        """Return one job with its output so far, every job without it, or None.

        The output is its owner's and (in the console) an admin's to read. Another caller's
        job answers like an unknown one, so its id reveals nothing either.
        """
        if job_id:
            job = self.jobs.get(job_id)
            if job is None:
                return None
            caller = current_caller()
            theirs = caller is None or job.owned_by(caller)
            whole = caller is not None and caller.full_admin and reads_console(caller, "admin")
            return job.as_dict() if theirs or whole else None
        return {
            "running": self.jobs.running(),
            "jobs": [job.as_dict(output=False) for job in self.jobs.list()],
        }

    def prepare_rpc(
        self,
        command: str,
        args: Mapping[str, Any] | None = None,
        *,
        buffer: io.StringIO | None = None,
        cancel: threading.Event | None = None,
        job: Job | None = None,
    ) -> Callable[[], dict[str, Any]]:
        """Resolve and parse one delegated command now; return the call that runs it.

        Every refusal - an unknown path (LookupError), a command kept off the control plane or
        in the console (PermissionError), arguments that do not parse - is raised here, before
        anything runs, so a background job is only ever started for a command that will actually
        execute. *buffer* receives the output as it is written: how a job shows its progress.
        """
        cleaned = str(command).strip()
        words = cleaned.split()
        if not words:
            raise LookupError("rpc needs a command name")
        # The first word may spell the path with dots or slashes ('heartbeat.status');
        # every later word, and the tokens in args['argv'], are taken verbatim, so a
        # value such as 'C:/backups/v1.2' or a name with a space reaches the handler whole.
        parts = path_parts(words[0])
        if not parts:
            raise LookupError("rpc needs a command name")
        payload = dict(args or {})
        raw_argv = payload.get("argv")
        pending = [*parts[1:], *words[1:]]
        pending_argv = [str(item) for item in raw_argv] if isinstance(raw_argv, list) else []
        name = parts[0]
        candidates = [candidate for candidate in self.registry.commands() if candidate.name == name]
        if not candidates:
            raise LookupError(
                f"no module command named {name!r}; run 'kdx modules list' to see them"
            )
        target = top = candidates[0]
        top.declare_secrets()  # before any parse, so an error and the audit can mask
        walked = [name]
        local_only = not top.remote
        required = _required_role(top)
        while target.subcommands:
            source = pending if pending else pending_argv
            if not source:
                break
            child = target.find(source[0])
            if child is None:
                if target.handler is not None:
                    break
                trail = " ".join(walked)
                raise LookupError(
                    f"{trail} has no subcommand {source[0]!r}; try 'kdx {trail} --help'"
                )
            source.pop(0)
            target = child
            walked.append(child.name)
            local_only = local_only or not child.remote
            required = max(required, _required_role(child), key=role_rank)
        trailing = pending
        payload["argv"] = pending_argv
        args = payload
        if job is not None:
            job.command = " ".join(walked)
        handler = target.handler
        if handler is None:
            raise LookupError(f"{name} is a command group; name one of its subcommands")
        if local_only:
            raise PermissionError(
                f"'kdx {' '.join(walked)}' runs only on the daemon's own terminal "
                "(the module declared it remote=False)"
            )
        caller = current_caller()
        path = " ".join(walked)
        if refusal := rpc_refusal(caller, required, path) or command_refusal(self, top, path):
            raise PermissionError(refusal)
        namespace = self._rpc_namespace(target, args, trailing, words)
        request = CliRequest(
            context=self.context,
            command=cleaned,
            namespace=namespace,
            options={"chassis": self, "rpc": True, "cancel": cancel},
            caller=caller,
        )

        def run() -> dict[str, Any]:
            with capture_output(buffer) as captured:
                exit_code = run_handler(handler, request)
            return {
                "command": cleaned,
                "exit_code": exit_code,
                "output": captured_text(captured),
                "module": target.module_name or top.module_name or name,
                "health": self.registry.health_for(name),
                "path": " ".join(walked),
                "depth": len(walked),
            }

        return run

    def _rpc_namespace(
        self,
        target: CliCommand,
        args: Mapping[str, Any] | None,
        trailing: Sequence[str] = (),
        words: Sequence[str] = (),
    ) -> Any:
        """Turn delegated args into the namespace the handler expects.

        A client may send declared options directly (a mapping such as '{"lines": 5}') or the
        raw tokens it received after a double dash ({"argv": ["-n", "5"]}); the second form is
        parsed against the command's own declarative arguments, as the operator would see them.
        """
        payload = dict(args or {})
        argv = payload.pop("argv", None)
        tokens = [str(item) for item in argv] if isinstance(argv, list) else []
        tokens.extend(str(item) for item in trailing)
        parser = _RpcArgumentParser(prog=target.name, allow_abbrev=False, add_help=False)
        add_command_arguments(parser, target.args)
        try:
            namespace = parser.parse_args(tokens)
        except _RpcArgumentError as exc:  # a mistyped '--pass VALUE' is not echoed
            raise LookupError(rpc_parse_error(target, exc, tokens, words)) from exc
        # A mapping value gets the checks a token would (declared, type, choices), or
        # '--remote' and the web console could hand a handler what the terminal refuses.
        skip = (argparse.SUPPRESS, "help")
        declared = {action.dest: action for action in parser._actions if action.dest not in skip}
        try:
            for key, value in payload.items():
                action = declared.get(str(key))
                if action is None:
                    known = ", ".join(sorted(declared)) or "none"
                    raise TypeError(
                        f"{target.name!r} declares no argument {key!r} (it accepts: {known})"
                    )
                setattr(namespace, action.dest, _checked_rpc_value(target.name, action, value))
        except TypeError as exc:  # a secret command's refused value is not quoted back
            raise TypeError(rpc_parse_error(target, exc, tokens, words)) from exc
        return namespace

    def declared_contracts(self) -> tuple[tuple[str, ContractRow], ...]:
        """Return every declared file with the project or module that declared it."""
        rows: list[tuple[str, ContractRow]] = [("project", row) for row in self.project_contracts]
        for name, declared in self.registry.contracts_by_module().items():
            rows.extend((name, row) for row in declared)
        return tuple(rows)

    def register_contracts(self, rows: Any) -> tuple[ContractRow, ...]:
        """Add project-level rows to verify; return everything declared so far.

        An embedding project owns rows the same way a module does: it states them once,
        and the chassis reads them back through 'kdx doctor' and 'kdx contracts check'.
        """
        self.project_contracts = dedupe_rows(self.project_contracts + contract_rows(rows))
        return self.project_contracts

    def contract_report(self) -> ContractReport:
        """Hash the declared files under the project's contract directory, never write one."""
        root = Path(self.project.contract_dir) if self.project is not None else None
        return verify_contracts([row for _, row in self.declared_contracts()], root)

    def _chassis_diagnostics(self) -> list[DiagnosticCheck]:
        """Contribute the chassis' own checks to the unified diagnostics report."""
        checks: list[DiagnosticCheck] = []
        for key, hint in self.config.unknown_keys(self.registry.names()):
            checks.append(
                diagnostic_check(
                    name="unknown-key",
                    message=f"{key}{_advice(hint)}",
                    severity=DiagnosticSeverity.WARNING,
                    hint="remove the key or spell it the way the chassis reads it",
                    module="chassis",
                )
            )
        contracts = self.contract_report()
        if contracts.rows:
            checks.append(
                diagnostic_check(
                    name="contracts",
                    message=f"contracts: {contracts.summary()}",
                    severity=(
                        DiagnosticSeverity.INFO if contracts.ok else DiagnosticSeverity.WARNING
                    ),
                    hint="run 'kdx contracts check' for the named files; the chassis "
                    "never rewrites them",
                    module="chassis",
                )
            )
        strict = self.config.get_bool("core.modules.strict_discovery", False)
        for failure in self.discovery.failures:
            checks.append(
                diagnostic_check(
                    name="discovery",
                    message=failure.describe(),
                    severity=(DiagnosticSeverity.ERROR if strict else DiagnosticSeverity.WARNING),
                    hint="run 'kdx modules list' for the full import error"
                    + ("; boot is refused" if strict else ""),
                    module="chassis",
                )
            )
        for name, keys in self.registry.settings_collisions().items():
            checked = ", ".join(f"modules.{name}.{key}" for key in keys)
            checks.append(
                diagnostic_check(
                    name="module-setting",
                    message=f"module {name} declares {', '.join(repr(key) for key in keys)} "
                    f"in its own configuration schema; the chassis reads {checked} as "
                    "lifecycle control",
                    severity=DiagnosticSeverity.WARNING,
                    hint="rename the module's own key, or set the chassis key explicitly",
                    module="chassis",
                )
            )
        for optional in self.discovery.optional:
            checks.append(
                diagnostic_check(
                    name="optional-dependency",
                    message=optional.describe(),
                    severity=DiagnosticSeverity.INFO,
                    hint=optional.hint,
                    module="chassis",
                )
            )
        for name in self._failed_modules():
            checks.append(
                diagnostic_check(
                    name="module-state",
                    message=f"module {name} is FAILED",
                    severity=DiagnosticSeverity.ERROR,
                    hint="run 'kdx modules show' " + name + " for its last error",
                    module="chassis",
                )
            )
        scheduler = self.scheduler
        if scheduler is not None:
            for task in scheduler.failing_tasks():
                checks.append(
                    diagnostic_check(
                        name="scheduled-task",
                        message=(
                            f"task {task.name} failed {task.failures} time(s): {task.last_error}"
                        ),
                        severity=DiagnosticSeverity.WARNING,
                        hint="the task still runs on schedule; inspect its last error",
                        module=task.module or "chassis",
                    )
                )
        limiters = self.context.limiters
        for row in limiters.states() if limiters is not None else ():
            if row["cooling_down"]:
                checks.append(
                    diagnostic_check(
                        name="limiter",
                        message=(
                            f"limiter {row['name']} is cooling down for "
                            f"{row['cooldown_seconds']:.0f}s {row['cooldown_reason']}".rstrip()
                        ),
                        severity=DiagnosticSeverity.WARNING,
                        hint=f"'kdx limiter clear {row['name']}' ends the cooldown early",
                        module="chassis",
                    )
                )
            elif row["remaining_today"] == 0:
                checks.append(
                    diagnostic_check(
                        name="limiter",
                        message=f"limiter {row['name']} spent its daily budget",
                        severity=DiagnosticSeverity.WARNING,
                        hint="the budget resets at local midnight",
                        module="chassis",
                    )
                )
        locks = self.locks
        if locks is not None:
            for stale in locks.stale_names():
                checks.append(
                    diagnostic_check(
                        name="named-lock",
                        message=f"lock {stale} was left behind by a process that is gone",
                        severity=DiagnosticSeverity.INFO,
                        hint="the lock is free; the file only records the last owner",
                        module="chassis",
                    )
                )
        if self.instance_lock is not None and self.instance_lock.is_stale():
            checks.append(
                diagnostic_check(
                    name="instance-lock",
                    message=f"stale lock payload at {self.instance_lock.path}",
                    severity=DiagnosticSeverity.WARNING,
                    hint="the owning process is gone; the lock itself is free",
                    module="chassis",
                )
            )
        return checks + security_checks(self)  # level, sleeping tokens (security/doctor.py)

    def run_once(self) -> int:
        """Publish a single tick; the frictionless path for CI and smoke tests."""
        if self.state is not ChassisState.RUNNING:
            raise ChassisError(
                "the chassis is not running",
                hint="Call start() before run_once().",
            )
        self.bus.publish(
            TICK_EVENT,
            {"tick": 1, "uptime": round(self.context.uptime(), 3)},
            source="chassis",
        )
        self._run_due_tasks()
        return int(self.exit_code)

    def shutdown(self) -> int:
        """Stop modules, restore signals, close log handlers; return the exit code."""
        self.signals.flush_notes()
        code = int(self.exit_code)
        served = self.logger if self.state is ChassisState.RUNNING else self.logger.child(QUIET)
        reason = (
            f"{TAG_NOTE} aborted by {signal_name(self.signals.signal_number)}"
            if self.signals.signal_number is not None
            else f"{TAG_OK} chassis stopped"
        )
        self.bus.publish(
            "core.stopping",
            {"signal": self.signals.signal_number, "exit_code": code},
            source="chassis",
        )
        budget = Budget(self.config.get_float("core.lifecycle.stop_timeout", 5.0))
        self.stop_ipc(timeout=budget.share(0.5))  # a slow request leaves modules their half
        self._stop_jobs(timeout=budget.left())
        self._stop_children(timeout=budget.left())
        self.stop_scheduler(timeout=budget.left())
        self.registry.stop_all(timeout=budget.left())
        if self.async_runtime is not None:
            self.async_runtime.stop(timeout=budget.left() or None)
        self._release_named_locks()
        self._release_instance_lock()
        self.state = ChassisState.STOPPED
        self.bus.publish("core.stopped", {"exit_code": code}, source="chassis")
        served.info(reason, exit_code=code)
        self.signals.uninstall()
        close_logger(self.context.logs.root_logger)
        return code

    def _stop_children(self, timeout: float) -> None:
        """End limiter waits and kill supervised child processes before modules stop.

        A module blocked in run_process() or limiter.acquire() holds a thread the
        shutdown must join; releasing it first is what keeps the stop inside its budget.
        """
        context = self.context
        if context.limiters is not None:
            context.limiters.stop()
        if context.processes is not None:
            context.processes.terminate_all(timeout=timeout)

    def _stop_jobs(self, timeout: float) -> None:
        """Cancel every running job and wait for it, before the modules it uses stop.

        A job runs a module's handler; stopping the module under it, or letting the
        interpreter cut its daemon thread mid-write, is exactly the unclean ending the
        shutdown contract forbids. A job that ignores its cancel past *timeout* is
        recorded as abandoned, so the audit says what the daemon left behind.
        """
        cancelled = self.jobs.cancel_all()
        if not cancelled:
            return
        self.logger.info(f"{TAG_NOTE} cancelling {len(cancelled)} running job(s)")
        for job in self.jobs.wait(timeout=timeout):
            self.logger.warning(
                f"{TAG_NOTE} job still running at shutdown", job=job.id, command=job.command
            )
            if self.audit is not None:
                self.audit.record(
                    "job",
                    caller=None,
                    outcome="abandoned at shutdown",
                    command=job.command,
                    detail={"id": job.id, "user": job.user or None},
                )

    def collect_cli(self, surface: CliSurface) -> list[CliCommand]:
        """Let modules inject their commands into *surface* (argparse, menus, docs)."""
        return self.registry.collect_cli(surface)

    @property
    def exit_code(self) -> Any:
        """Return the exit code the chassis would exit with right now."""
        from ..constants import ExitCode

        if self.signals.signal_number is not None:
            return ExitCode.from_signal(self.signals.signal_number)
        if self._failed_modules():
            return ExitCode.ERROR
        return ExitCode.SUCCESS

    def health_report(self) -> dict[str, Any]:
        """Return the inspection payload rendered by 'kdx doctor'."""
        return {
            "schema": DOCTOR_SCHEMA_VERSION,
            "app": {
                "name": self.context.app_name,
                "distribution": PACKAGE_NAME,
                "version": __version__,
                "core_api": CORE_API_VERSION,
                "state": self.state.value,
                "uptime_seconds": round(self.context.uptime(), 3),
            },
            "runtime": {
                "python": sys.version.split()[0],
                "executable": sys.executable or "(unknown)",
                "platform": platform.platform(),
                "pid": os.getpid(),
                "cwd": str(Path.cwd()),
                "argv": mask_argv(sys.argv),  # any viewer reads this: no --ipc-token value
                "encoding": {"stdout": _encoding("stdout"), "stderr": _encoding("stderr")},
            },
            "paths": self.paths.as_dict(),
            "config": {
                "file": str(self.config.config_file) if self.config.config_file else None,
                "env_file": str(self.config.env_file) if self.config.env_file else None,
                "prefix": self.config.prefix,
                "keys": len(self.config.keys()),
                "unknown": [
                    {"key": key, "suggestion": hint, "origin": self.config.origin_of(key)}
                    for key, hint in self.config.unknown_keys(self.registry.names())
                ],
                "project_keys": list(self.config.project_keys()),
                "secrets": list(self.config.secret_keys()),
                "aliases": self.config.env_aliases(),
                "reloads": self.reloads,
            },
            "logging": self.context.logs.stats(),
            "modules": self.registry.health(),
            "cli": {"collisions": self.registry.cli_collisions(self.reserved_cli)},
            "discovery": self.discovery.as_dict(),
            "project": self.project.as_dict() if self.project is not None else None,
            "contracts": self.contract_report().as_dict(),
            "signals": self.signals.as_dict(),
            "bus": self.bus.stats(),
            "memory": process_memory(),
            "instance": {
                "lock": str(self.paths.lock_file),
                "enabled": self._instance_lock_wanted(),
                "held": bool(self.instance_lock.held) if self.instance_lock else False,
                "holder": self._lock_holder(),
                "daemon": self._daemon_endpoint(),
            },
            "async": self.async_runtime.as_dict()
            if self.async_runtime is not None
            else {"running": False},
            "supervision": self.supervisor.as_dict()
            if self.supervisor is not None
            else {"watched": 0},
            "scheduler": self.scheduler.stats() if self.scheduler is not None else {"scheduled": 0},
            "locks": self.locks.as_dict() if self.locks is not None else {"held": 0},
            "static": [mount.as_dict() for mount in self.ipc_static],
            "diagnostics": aggregate_diagnostics(
                self._chassis_diagnostics() + self.registry.diagnostics()
            ),
            "ipc": self.ipc.as_dict()
            if self.ipc is not None
            else {"running": False, "requests": 0},
            "ipc_file": str(self.paths.state_dir / DISCOVERY_NAME),
        }

    def describe(self) -> str:
        """Return the banner printed by 'kdx doctor'."""
        report = self.health_report()
        app = report["app"]
        return (
            f"{format_version()} | app={app['name']} state={app['state']} "
            f"modules={report['modules']['total']} python={report['runtime']['python']}"
        )

    def _failed_modules(self) -> list[str]:
        return self.registry.failed()

    def _require_state(self, *allowed: ChassisState) -> None:
        if self.state not in allowed:
            raise ChassisError(
                f"chassis is in state {self.state.value}; expected "
                f"{', '.join(state.value for state in allowed)}",
                hint="Create the chassis, then initialize(), start(), shutdown().",
            )

    def __enter__(self) -> Chassis:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.shutdown()


def stdin_is_tty() -> bool:
    """Return True when an interactive wizard can safely prompt."""
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except (ValueError, OSError):
        return False


def _encoding(name: str) -> str:
    stream = getattr(sys, name, None)
    return str(getattr(stream, "encoding", "unknown"))
