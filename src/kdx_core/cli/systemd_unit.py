"""The systemd unit behind 'kdx service' on Linux: a user unit, or with --system a system unit.

A user unit ('systemctl --user', ~/.config/systemd/user) starts at logon and needs no
rights. A system unit ('systemctl', /etc/systemd/system) starts at boot with nobody logged
in, can be ordered against other system services ('--before pve-guests.service'), and
runs as root: only root installs or removes one. Both stop the daemon with SIGTERM and count
its exit codes for SIGINT and SIGTERM (130, 143) as a clean stop. '--kill-mode process' lets
a child the daemon is waiting on finish when the daemon is stopped; without it systemd's
default (control-group) ends every process of the unit.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ..kernel.cli_contract import CliArgument, CliRequest
from .render import tr

SYSTEM_UNIT_DIR = Path("/etc/systemd/system")
DEFAULT_STOP_TIMEOUT = 30
UNIT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.@\\-]{0,254}$")
ORDERING = ("after", "before", "wants")
KILL_MODES = ("control-group", "process", "mixed", "none")


@dataclass(frozen=True, slots=True)
class UnitOptions:
    """Where the unit lives and how it is ordered against other units."""

    system: bool = False
    after: tuple[str, ...] = ()
    before: tuple[str, ...] = ()
    wants: tuple[str, ...] = ()
    stop_timeout: int = DEFAULT_STOP_TIMEOUT
    kill_mode: str = ""

    @property
    def customised(self) -> bool:
        """True when an option that only systemd understands was given."""
        return bool(self.after or self.before or self.wants or self.kill_mode) or (
            self.stop_timeout != DEFAULT_STOP_TIMEOUT
        )


def scope_argument() -> CliArgument:
    """Return '--system', shared by install, uninstall and status."""
    return CliArgument(
        ("--system",),
        dest="system",
        action="store_true",
        help="Linux, as root: a system unit that starts at boot, not a user unit.",
    )


def unit_arguments() -> tuple[CliArgument, ...]:
    """Return the systemd options of 'kdx service install': ordering, then stopping."""
    # Each help is a literal, so 'kdx locale extract' finds it.
    return (
        CliArgument(
            ("--after",),
            dest="after",
            metavar="UNIT",
            action="append",
            help="Start after this systemd unit (repeatable).",
        ),
        CliArgument(
            ("--before",),
            dest="before",
            metavar="UNIT",
            action="append",
            help="Start before this systemd unit (repeatable).",
        ),
        CliArgument(
            ("--wants",),
            dest="wants",
            metavar="UNIT",
            action="append",
            help="Also start this systemd unit (repeatable).",
        ),
        *stop_arguments(),
    )


def stop_arguments() -> tuple[CliArgument, ...]:
    """Return the options that say how systemd stops the daemon."""
    return (
        CliArgument(
            ("--timeout-stop",),
            dest="timeout_stop",
            metavar="SECONDS",
            type="int",
            minimum=1,
            maximum=3600,
            help="Seconds systemd waits for a clean stop [30].",
        ),
        CliArgument(
            ("--kill-mode",),
            dest="kill_mode",
            metavar="MODE",
            choices=KILL_MODES,
            help="Which processes systemd stops: control-group | process | mixed | none "
            "[systemd's default, control-group].",
        ),
    )


def read_unit_options(request: CliRequest) -> UnitOptions:
    """Return the unit options of *request*; ValueError names a unit systemd would refuse."""
    lists: dict[str, tuple[str, ...]] = {}
    for word in ORDERING:
        names = tuple(str(name).strip() for name in request.option(word, None) or ())
        for name in names:
            if not UNIT_NAME.match(name):
                raise ValueError(tr("{name} is not a systemd unit name", name=repr(name)))
        lists[word] = names
    kill_mode = str(request.option("kill_mode", "") or "").strip()
    if kill_mode and kill_mode not in KILL_MODES:
        raise ValueError(
            tr(
                "{mode} is not a kill mode: control-group | process | mixed | none",
                mode=repr(kill_mode),
            )
        )
    return UnitOptions(
        system=request.flag("system"),
        after=lists["after"],
        before=lists["before"],
        wants=lists["wants"],
        stop_timeout=int(request.option("timeout_stop", DEFAULT_STOP_TIMEOUT)),
        kill_mode=kill_mode,
    )


def is_root() -> bool:
    """True when this process runs as root (tests replace it)."""
    return hasattr(os, "geteuid") and os.geteuid() == 0


def systemctl(options: UnitOptions) -> tuple[str, ...]:
    """Return 'systemctl' for a system unit, 'systemctl --user' for a user unit."""
    return ("systemctl",) if options.system else ("systemctl", "--user")


def unit_dir(options: UnitOptions, home: Path) -> Path:
    """Return the folder the unit file goes to."""
    return SYSTEM_UNIT_DIR if options.system else home / ".config" / "systemd" / "user"


def unit_note(options: UnitOptions, user: str) -> str:
    """Return the line printed after a successful install."""
    if options.system:
        return "a system unit: starts at boot, as root, with nobody logged in"
    return "to start at boot without logging in: loginctl enable-linger " + user


def _quote(part: str) -> str:
    # '%' starts a systemd specifier ('%h', '%u'); a literal one is written '%%'.
    if not part.isprintable():  # a line break would start a setting of its own
        raise ValueError(tr("{path} holds a control character", path=repr(part)))
    escaped = part.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return '"' + escaped + '"'


def _exec(command: Sequence[str]) -> list[str]:
    # '$NAME' in an argument is a variable to systemd; the program's own path is taken as it is.
    return [
        _quote(part) if at == 0 else _quote(part).replace("$", "$$")
        for at, part in enumerate(command)
    ]


def _once(names: Sequence[str]) -> tuple[str, ...]:
    """Return *names* with each listed once, in the order first given."""
    return tuple(dict.fromkeys(names))


def _value(text: str) -> str:
    """Return *text* safe for a plain systemd setting: specifiers escaped, one line."""
    return str(text).replace("%", "%%").replace("\r", " ").replace("\n", " ")


def unit_text(name: str, command: Sequence[str], root: Path, options: UnitOptions) -> str:
    """Return the unit file that runs *command* in *root*."""
    after = _once(("network-online.target", *options.after))
    # A system unit may pull the network in; a user unit cannot start a system target.
    wants = _once((("network-online.target",) if options.system else ()) + options.wants)
    before = _once(options.before)
    ordering = [f"After={' '.join(after)}"]
    ordering += [f"Wants={' '.join(wants)}"] if wants else []
    ordering += [f"Before={' '.join(before)}"] if before else []
    kill = [f"KillMode={options.kill_mode}"] if options.kill_mode else []
    return "\n".join(
        [
            "[Unit]",
            f"Description={_value(f'kdx daemon {name} ({root})')}",
            *ordering,
            "",
            "[Service]",
            "Type=simple",
            f"WorkingDirectory={_value(str(root))}",
            f"ExecStart={' '.join(_exec(command))}",
            "Restart=on-failure",
            "RestartSec=5",
            "KillSignal=SIGTERM",
            *kill,
            f"TimeoutStopSec={options.stop_timeout}",
            "SuccessExitStatus=130 143",
            "",
            "[Install]",
            f"WantedBy={'multi-user.target' if options.system else 'default.target'}",
            "",
        ]
    )


def runs_project(text: str, root: Path) -> bool:
    """Return True when the unit *text* is one of ours that runs the project in *root*.

    The working folder alone is not enough: a unit of the owner's own may sit in the project too.
    """
    lines = [line.strip() for line in text.splitlines()]
    try:
        daemon = " ".join(_exec(("", "--home", str(root), "run"))[1:])
    except ValueError:  # no unit can name such a folder
        return False
    ends = (daemon, daemon.replace("$$", "$"))  # up to 0.17 a '$' was written as it is
    starts = any(line.startswith("ExecStart=") and line.endswith(ends) for line in lines)
    return starts and f"WorkingDirectory={_value(str(root))}" in lines
