"""'kdx service': start the daemon by itself when you log in, on every platform.

Each host has one native way to keep a user's program running, and the chassis uses it
rather than shipping a supervisor of its own:

- Windows: a Task Scheduler task that runs at logon, defined by XML (no 261-character
  command limit), started through pythonw.exe so no console window stays open, and
  restarted by Task Scheduler if it fails;
- Linux: a systemd user unit ('systemctl --user'), restarted on failure; with '--system',
  run as root, a system unit that starts at boot (see systemd_unit.py);
- macOS: a launchd LaunchAgent, restarted on failure.

All of them run '<python> -m kdx_core --home <root> run' as the current user, with
no administrator rights unless '--system' asks for a system unit. 'kdx service install
--print' shows the definition and the commands and changes nothing; 'uninstall' first
stops the daemon cleanly over its control plane, then removes the definition.
"""

from __future__ import annotations

import getpass
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from ..constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ..kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ..kernel.ipc import DISCOVERY_NAME, SHUTDOWN_PATH, IpcDiscovery
from ..system_tools import windows_tool
from . import service_others as known
from . import systemd_unit as units
from .launchd_plist import launchd_plist
from .render import print_key_values, tr, write_line
from .service_name import SERVICE_NAME, service_name
from .windows_task import task_xml

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..kernel.chassis import Chassis

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]
TASK_FOLDER = "kdx"


def run_command(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run one service-manager command and capture what it says."""
    return subprocess.run(list(argv), capture_output=True, text=True, timeout=60, check=False)


@dataclass(frozen=True, slots=True)
class ServicePlan:
    """What installing the service means on this host: a file and the commands around it."""

    platform: str
    name: str
    definition_path: Path
    definition: str
    install: tuple[tuple[str, ...], ...]
    uninstall: tuple[tuple[str, ...], ...]
    status: tuple[str, ...]
    encoding: str = "utf-8"
    note: str = ""
    system: bool = False


PRINT_ARG = CliArgument(
    ("--print",),
    dest="print_only",
    action="store_true",
    help="Show the definition and commands; change nothing.",
)


def service_command() -> CliCommand:
    """Return the 'kdx service' group."""
    name_arg = CliArgument(
        ("--service",),
        dest="service_name",
        metavar="NAME",
        help="Service name [kdx-<project>].",
    )
    return CliCommand(
        name="service",
        help="Start the daemon automatically at logon (Task Scheduler, systemd, launchd).",
        group="core",
        subcommands=(
            CliCommand(
                name="install",
                help="Register the daemon to start at logon, and start it now.",
                handler=_install,
                group="core",
                args=(name_arg, PRINT_ARG, units.scope_argument(), *units.unit_arguments()),
            ),
            CliCommand(
                name="uninstall",
                help="Stop the daemon cleanly and remove the logon registration.",
                handler=_uninstall,
                group="core",
                args=(name_arg, units.scope_argument()),
            ),
            CliCommand(
                name="status",
                help="Say whether the service is registered and the daemon answers.",
                handler=_status,
                group="core",
                args=(name_arg, units.scope_argument()),
            ),
        ),
    )


def interpreter(platform: str) -> str:
    """Return the Python that runs the daemon; pythonw on Windows, so no console opens."""
    executable = Path(sys.executable)
    if platform == "windows":
        windowless = executable.with_name("pythonw.exe")
        if windowless.is_file():
            return str(windowless)
    return str(executable)


def daemon_arguments(root: Path) -> list[str]:
    return ["-m", "kdx_core", "--home", str(root), "run"]


def build_plan(
    chassis: Chassis,
    name: str,
    *,
    platform: str | None = None,
    home: Path | None = None,
    unit: units.UnitOptions | None = None,
) -> ServicePlan:
    """Describe the service for *platform* (default: this host) without touching anything."""
    system = platform or this_platform()
    root = Path(chassis.paths.root)
    python = interpreter(system)
    arguments = daemon_arguments(root)
    user_home = home or Path.home()
    if system == "windows":
        task = f"\\{TASK_FOLDER}\\{name}"
        xml_path = Path(chassis.paths.state_dir) / "service" / f"{name}.xml"
        return ServicePlan(
            platform=system,
            name=task,
            definition_path=xml_path,
            definition=task_xml(python, arguments, root, name, _user()),
            install=(
                (windows_tool("schtasks"), "/Create", "/TN", task, "/XML", str(xml_path), "/F"),
                (windows_tool("schtasks"), "/Run", "/TN", task),
            ),
            uninstall=((windows_tool("schtasks"), "/Delete", "/TN", task, "/F"),),
            status=(windows_tool("schtasks"), "/Query", "/TN", task, "/FO", "LIST"),
            encoding="utf-16",
            note="starts at every logon of this user; no administrator rights needed",
        )
    if system == "macos":
        label = f"local.kdx.{name}"
        plist = user_home / "Library" / "LaunchAgents" / f"{label}.plist"
        domain = f"gui/{os.getuid()}" if hasattr(os, "getuid") else "gui/0"
        return ServicePlan(
            platform=system,
            name=label,
            definition_path=plist,
            definition=launchd_plist(
                label, [python, *arguments], root, Path(chassis.paths.log_dir)
            ),
            install=(("launchctl", "bootstrap", domain, str(plist)),),
            uninstall=(("launchctl", "bootout", domain, str(plist)),),
            status=("launchctl", "print", f"{domain}/{label}"),
            note="a LaunchAgent: starts at login, restarted if it fails",
        )
    options = unit or units.UnitOptions()
    unit_name, ctl = f"{name}.service", units.systemctl(options)
    return ServicePlan(
        platform="linux",
        name=unit_name,
        definition_path=units.unit_dir(options, user_home) / unit_name,
        definition=units.unit_text(name, [python, *arguments], root, options),
        install=((*ctl, "daemon-reload"), (*ctl, "enable", "--now", unit_name)),
        uninstall=((*ctl, "disable", "--now", unit_name), (*ctl, "daemon-reload")),
        status=(*ctl, "is-active", unit_name),
        note=units.unit_note(options, _user()),
        system=options.system,
    )


def this_platform() -> str:
    if os.name == "nt":
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


def _user() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError):  # pragma: no cover - a host with no user name
        return "USER"


def _chassis(request: CliRequest) -> Chassis:
    return cast("Chassis", request.options.get("chassis") or request.context.chassis)


def _plan(request: CliRequest, *, changes: bool = True) -> ServicePlan | None:
    """Return the plan, or None after saying why it is refused (a usage error)."""
    chassis = _chassis(request)
    if (shown := request.option("name")) is not None:  # the console's name: easily mistaken
        name = shown if SERVICE_NAME.fullmatch(shown) else "NAME"
        return _refuse(tr("--name is no service name; did you mean --service {name}?", name=name))
    try:
        unit = units.read_unit_options(request)
    except ValueError as exc:
        return _refuse(str(exc))
    if (unit.system or unit.customised) and this_platform() != "linux":
        return _refuse(tr("--system and the unit options need systemd (Linux)"))
    if unit.system and changes and not units.is_root() and not request.flag("print_only"):
        return _refuse(tr("--system changes /etc/systemd/system: run it as root"))
    try:
        name = service_name(chassis, request.option("service_name"))
    except ValueError as exc:
        return _refuse(str(exc))
    return build_plan(chassis, name, unit=unit)


def _refuse(message: str) -> ServicePlan | None:
    write_line(f"{TAG_ERROR} {message}")
    return None


def _runner(request: CliRequest) -> Runner:
    """Return the function that runs service-manager commands (tests replace run_command)."""
    return run_command


def _shown(command: Sequence[str]) -> str:
    return " ".join(f'"{part}"' if " " in part else part for part in command)


def _print_plan(plan: ServicePlan) -> int:
    print_key_values(
        [("platform", plan.platform), ("service", plan.name), ("definition", plan.definition_path)]
    )
    write_line(plan.definition.rstrip("\n"))
    for command in plan.install:
        write_line(f"$ {_shown(command)}")
    write_line(f"{TAG_NOTE} --print changed nothing")
    return int(ExitCode.SUCCESS)


def _install(request: CliRequest) -> int:
    plan = _plan(request)
    if plan is None:
        return int(ExitCode.USAGE_ERROR)
    if request.flag("print_only"):
        return _print_plan(plan)
    if known.refuse_foreign(plan, Path(_chassis(request).paths.root), _runner(request)):
        return int(ExitCode.ERROR)
    fresh = not plan.definition_path.exists()
    plan.definition_path.parent.mkdir(parents=True, exist_ok=True)
    plan.definition_path.write_text(plan.definition, encoding=plan.encoding)
    if (code := _register(request, plan)) and fresh:
        plan.definition_path.unlink(missing_ok=True)  # nothing half-installed stays behind
    return code


def _register(request: CliRequest, plan: ServicePlan) -> int:
    """Run the service manager's commands and report; return the exit code."""
    run = _runner(request)
    for command in plan.install:
        try:
            completed = run(command)
        except (OSError, subprocess.SubprocessError) as exc:
            write_line(
                f"{TAG_ERROR} " + tr("{program} could not run: {exc}", program=command[0], exc=exc)
            )
            return int(ExitCode.ERROR)
        if completed.returncode != 0:
            reason = (completed.stderr or completed.stdout or "").strip()
            write_line(
                f"{TAG_ERROR} "
                + tr(
                    "{shown} failed: {value}",
                    shown=_shown(command),
                    value=reason or completed.returncode,
                )
            )
            return int(ExitCode.ERROR)
    print_key_values([("service", plan.name), ("definition", plan.definition_path)])
    if plan.system:
        write_line(f"{TAG_OK} the daemon starts at boot and is starting now")
        write_line(f"{TAG_NOTE} check it: kdx service status --system")
    else:
        write_line(f"{TAG_OK} the daemon starts at logon and is starting now")
        write_line(f"{TAG_NOTE} check it: kdx service status   remove it: kdx service uninstall")
    write_line(f"{TAG_NOTE} {plan.note}")
    known.tell(_others(request, plan))  # two services for one project get in each other's way
    return int(ExitCode.SUCCESS)


def _answers(request: CliRequest, plan: ServicePlan) -> bool:
    """Return True when the service manager knows the service; one that cannot run may know it."""
    try:
        return _runner(request)(plan.status).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True


def _others(request: CliRequest, plan: ServicePlan) -> list[known.Registered]:
    """Return the services other than *plan* that run this project."""
    chassis = _chassis(request)
    paths = chassis.paths

    def answers(name: str) -> bool:
        other = build_plan(chassis, name)
        return other.definition_path != plan.definition_path and _answers(request, other)

    root, state = Path(paths.root), Path(paths.state_dir)
    found = known.services_of(root, plan.platform, Path.home(), state, answers)
    return known.but_not(plan, [*found, *known.twin(plan, root)])


def _stop_daemon(chassis: Chassis) -> bool:
    """Stop a running daemon over its control plane; True when one was asked to stop."""
    discovery = IpcDiscovery.load(Path(chassis.paths.state_dir) / DISCOVERY_NAME)
    if discovery is None or not discovery.is_process_alive():
        return False
    try:
        code, _ = discovery.request(SHUTDOWN_PATH, method="POST", timeout=5)
    except OSError:
        return False
    return code == 200


def _uninstall(request: CliRequest) -> int:
    plan = _plan(request)
    if plan is None:
        return int(ExitCode.USAGE_ERROR)
    if known.refuse_foreign(plan, Path(_chassis(request).paths.root), _runner(request)):
        return int(ExitCode.ERROR)
    on_disk = plan.platform != "windows" and plan.definition_path.exists()
    if not on_disk and not _answers(request, plan) and (others := _others(request, plan)):
        known.refuse_wrong_name(plan.name, others)
        return int(ExitCode.ERROR)
    if _stop_daemon(_chassis(request)):
        write_line(f"{TAG_OK} asked the running daemon to stop cleanly")
    run = _runner(request)
    failures = 0
    for command in plan.uninstall:
        try:
            completed = run(command)
        except (OSError, subprocess.SubprocessError) as exc:
            write_line(
                f"{TAG_ERROR} " + tr("{program} could not run: {exc}", program=command[0], exc=exc)
            )
            return int(ExitCode.ERROR)
        if completed.returncode != 0:
            failures += 1
            reason = (completed.stderr or completed.stdout or "").strip()
            write_line(f"{TAG_NOTE} {_shown(command)}: {reason or completed.returncode}")
    if plan.definition_path.exists():
        plan.definition_path.unlink()
    if failures == len(plan.uninstall):
        write_line(
            f"{TAG_NOTE} " + tr("{name} was not registered; nothing to remove", name=plan.name)
        )
        return int(ExitCode.SUCCESS)
    if plan.system:
        write_line(f"{TAG_OK} " + tr("{name} removed; it no longer starts at boot", name=plan.name))
        return int(ExitCode.SUCCESS)
    write_line(
        f"{TAG_OK} " + tr("{name} removed; the daemon no longer starts at logon", name=plan.name)
    )
    return int(ExitCode.SUCCESS)


def _status(request: CliRequest) -> int:
    plan = _plan(request, changes=False)
    if plan is None:
        return int(ExitCode.USAGE_ERROR)
    chassis = _chassis(request)
    try:
        completed = _runner(request)(plan.status)
        registered = completed.returncode == 0
        detail = (completed.stdout or "").strip()
    except (OSError, subprocess.SubprocessError) as exc:
        registered, detail = False, str(exc)
    discovery = IpcDiscovery.load(Path(chassis.paths.state_dir) / DISCOVERY_NAME)
    alive = discovery is not None and discovery.is_process_alive()
    state = known.state_line(plan.platform, detail) if registered else "not registered"
    daemon = f"answering at {discovery.base_url()}" if alive and discovery else "not running"
    print_key_values(
        [
            ("service", plan.name),
            ("registered", "yes" if registered else "no"),
            ("manager says", state),
            ("daemon", daemon),
        ]
    )
    if not registered:
        known.advise_registration(_others(request, plan), plan.system)
    return int(ExitCode.SUCCESS)
