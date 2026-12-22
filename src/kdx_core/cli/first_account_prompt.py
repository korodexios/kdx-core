"""Opening the console to the network is a choice: say what it means, offer the first account.

'kdx init' and 'kdx config set core.ipc.host' call this when the bind address is not the
loopback. The first account is made exactly as the browser setup makes it (an admin with a
password, token shown once); no password ever reaches the output.
"""

from __future__ import annotations

import getpass
import ipaddress
import re
from collections.abc import Sequence
from typing import Any

from ..constants import TAG_ASK, TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ..kernel.ipc_wire import WILDCARD_HOSTS
from ..kernel.passwords import PasswordError
from ..kernel.prompts import ask_line
from ..kernel.user_passwords import has_admin
from ..kernel.users import UserError, UserStore, validate_name
from .password_prompt import ask_new_password
from .render import print_key_values, tr, write_line

LOOPBACK = "127.0.0.1"
LAN = WILDCARD_HOSTS[0]  # 0.0.0.0
HINT = "kdx users add NAME --role admin --password"
_ZONE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_HOSTNAME = re.compile(
    r"^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*$"
)


def valid_host(host: str) -> bool:
    """True for an IP address or a host name: the only text that may reach the config file."""
    if not host or any(c.isspace() or c == "#" or not c.isprintable() for c in host):
        return False
    address, scoped, zone = host.partition("%")
    if scoped and not _ZONE.fullmatch(zone):
        return False
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return not scoped and len(host) <= 253 and bool(_HOSTNAME.fullmatch(host))
    return parsed.version == 6 or not scoped


def is_loopback(host: str) -> bool:
    """True for the addresses only this computer can reach."""
    text = str(host).strip().strip("[]").lower()
    if text == "localhost":
        return True
    try:
        return ipaddress.ip_address(text).is_loopback
    except ValueError:
        return False


def announce_lan(host: str) -> None:
    """Say what a network address means for the console; nothing for the loopback."""
    if is_loopback(host):
        return
    write_line(
        f"{TAG_NOTE} "
        + tr(
            "Everyone on your network can open this console. "
            "The first account will ask for a code from this terminal (core.ui.setup_code)."
        )
    )


def choose_console_host(ux: Any, host: str) -> str:
    """Return *host* when given, else ask who may open the console (only when interactive)."""
    if host:
        return host
    if not ux.is_interactive():
        return LOOPBACK
    options: Sequence[str] = (
        tr("only this computer (default)"),
        tr("devices on my network"),
    )
    answer = ux.ask_choice(tr("Who may open the console?"), options, default=options[0])
    return LAN if answer == options[1] else LOOPBACK


def _default_name() -> str:
    try:
        return validate_name(getpass.getuser())
    except (UserError, OSError, KeyError):
        return ""


def _ask_name() -> str:
    """Ask for the account name until it is valid; ENTER takes the OS user name if usable."""
    default = _default_name()
    shown = f" [{default}]" if default else ""
    while True:
        try:
            answer = ask_line(f"{TAG_ASK} {tr('Name of the first administrator')}{shown}: ")
        except EOFError as exc:
            raise UserError("no name given") from exc
        try:
            return validate_name(answer.strip() or default)
        except UserError as exc:
            write_line(f"{TAG_ERROR} {exc}")


def prompt_first_account(
    users: UserStore, interactive: bool, name: str, password_stdin: bool
) -> int:
    """Create the first admin in *users*, or say how to do it later.

    Interactive: ask the name (unless given) and the password twice. Not interactive: only with
    both *name* and *password_stdin*; otherwise print the command that finishes the job.
    """
    if has_admin(users):
        return int(ExitCode.SUCCESS)
    if not interactive and not (name and password_stdin):
        write_line(f"{TAG_NOTE} " + tr("create the first account later: {command}", command=HINT))
        return int(ExitCode.SUCCESS)
    try:
        clean = validate_name(name) if name else _ask_name()
        token = users.add(clean, "admin", ask_new_password(password_stdin), unless_admin=True)
    except (UserError, PasswordError) as exc:
        write_line(f"{TAG_ERROR} {exc}")
        write_line(f"{TAG_NOTE} " + tr("create the first account later: {command}", command=HINT))
        return int(ExitCode.ERROR)
    print_key_values([("user", clean), ("role", "admin"), ("token", token)])
    write_line(
        f"{TAG_OK} " + tr("first account {name} created; this token is shown only now", name=clean)
    )
    return int(ExitCode.SUCCESS)
