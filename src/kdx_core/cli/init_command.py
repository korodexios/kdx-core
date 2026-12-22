"""'kdx init': scaffold a project; when its console is opened to the network, ask for the admin."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..constants import TAG_ERROR, TAG_NOTE, ExitCode
from ..kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ..kernel.users import USERS_FILE_NAME, UserStore
from .first_account_prompt import (
    announce_lan,
    choose_console_host,
    is_loopback,
    prompt_first_account,
    valid_host,
)
from .render import print_key_values, tr, write_line, write_status

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .init_project import ProjectTemplate

OPTIONS = (
    CliArgument(
        ("name",),
        nargs="?",
        metavar="NAME",
        help="project name; prompted when omitted",
    ),
    CliArgument(
        ("--path",),
        dest="path",
        metavar="DIR",
        help="target directory (default: ./<name>)",
    ),
    CliArgument(
        ("--author",),
        dest="author",
        metavar="TEXT",
        help="author or owner [Korodexios]",
    ),
    CliArgument(
        ("--ecosystem",),
        dest="ecosystem",
        metavar="CHOICE",
        help="python | fullstack (older word; --ui is the precise one)",
    ),
    CliArgument(
        ("--ui",),
        dest="ui",
        metavar="TIER",
        help="GUI tier: none | static | react | vue [none]; see 'kdx ui guide'",
    ),
    CliArgument(
        ("--container",),
        dest="container",
        action="store_true",
        help="also write a Dockerfile, compose.yaml and .dockerignore",
    ),
    CliArgument(
        ("--pm",),
        dest="pm",
        metavar="MANAGER",
        help="package manager of an app tier (react, vue): npm | bun | pnpm [npm]",
    ),
    CliArgument(
        ("--minimal",),
        dest="minimal",
        action="store_true",
        help="bare chassis: no example modules",
    ),
    CliArgument(
        ("--force",),
        dest="force",
        action="store_true",
        help="write into a directory that already holds files",
    ),
    CliArgument(
        ("--chassis-source",),
        dest="chassis_source",
        metavar="CHOICE",
        help="how the project resolves the chassis: index | git [index]",
    ),
    CliArgument(
        ("--admin",),
        dest="admin",
        metavar="NAME",
        help="with a network address: create this first admin (needs --password-stdin).",
    ),
    CliArgument(
        ("--password-stdin",),
        dest="password_stdin",
        action="store_true",
        help="read the first admin's password from one line of stdin.",
    ),
)


def init_command() -> CliCommand:
    """Return the 'kdx init' command."""
    return CliCommand(
        name="init",
        help="Scaffold a new project from the chassis template.",
        args=OPTIONS,
        handler=_init_command,
        group="core",
    )


def _text(request: CliRequest, name: str) -> str:
    return str(request.option(name) or "").strip()


def _console_host(ux: Any, given: str) -> str:
    """Return the address the console listens on, refusing text that is not one."""
    from .init_project import ProjectError

    host = choose_console_host(ux, given)
    if not valid_host(host):
        raise ProjectError(
            tr("{host} is not a usable address", host=repr(host)),
            hint=tr("use an IP address or a host name, e.g. 0.0.0.0 or 127.0.0.1"),
        )
    return host


def _init_command(request: CliRequest) -> int:
    """Scaffold a brand-new chassis project from a template."""
    from .init_project import ProjectError, init_project, prompt_project
    from .ux import UserExperience

    chassis = request.options.get("chassis") or request.context.chassis
    ux = UserExperience(chassis.config)
    try:
        project = prompt_project(
            ux,
            name=_text(request, "name"),
            author=_text(request, "author"),
            ecosystem=_text(request, "ecosystem"),
            minimal=bool(request.flag("minimal")),
            chassis_source=_text(request, "chassis_source"),
            ui=_text(request, "ui"),
            pm=_text(request, "pm"),
            container=bool(request.flag("container")),
        )
        host = _console_host(ux, _text(request, "ipc_host"))
        project = replace(project, host=host)
        target_text = _text(request, "path")
        target = Path(target_text).expanduser() if target_text else Path.cwd() / project.package
        result = init_project(target, project, force=bool(request.flag("force")))
    except ProjectError as exc:
        write_line(f"{TAG_ERROR} {exc}")
        if exc.hint:
            write_line(f"{TAG_NOTE} {exc.hint}")
        return int(ExitCode.ERROR)
    _report(project, result.root, len(result.files))
    if is_loopback(host):
        if _text(request, "admin"):
            write_line(f"{TAG_NOTE} " + tr("--admin is for a console the network reaches: skipped"))
            write_line(f"{TAG_NOTE} " + tr("the first sign-in on this machine makes the admin"))
        return int(ExitCode.SUCCESS)
    announce_lan(host)
    users = UserStore(result.root / "data" / USERS_FILE_NAME)
    return prompt_first_account(
        users, ux.is_interactive(), _text(request, "admin"), request.flag("password_stdin")
    )


def _report(project: ProjectTemplate, root: Path, files: int) -> None:
    from .chassis_source import CHASSIS_SOURCES
    from .init_project import ECOSYSTEMS

    write_status(tr("project {name} created", name=project.name))
    print_key_values(
        [
            ("root", str(root)),
            ("package", project.package),
            ("ecosystem", ECOSYSTEMS[project.ecosystem]),
            ("ui", project.ui),
            ("container", "Dockerfile + compose.yaml" if project.container else "no"),
            ("modules", "(bare chassis)" if project.minimal else "app"),
            ("files written", files),
            ("chassis", f"kdx-core {project.core_version}"),
            ("chassis dependency", CHASSIS_SOURCES[project.chassis_source]),
        ]
    )
    write_line(
        f"{TAG_NOTE} "
        + tr(
            "next: cd {root} && uv sync --extra dev && uv run {script} run",
            root=root,
            script=project.script,
        )
    )
    write_line(
        f"{TAG_NOTE} "
        + tr("without uv: pip install -e '.[dev]' && {script} run", script=project.script)
    )
