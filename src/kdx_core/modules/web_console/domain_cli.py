"""'kdx ui domain': let people reach the daemon by a name, in one command.

A name in front of the daemon needs up to three settings: the name in ``core.ipc.allowed_hosts``
(else a browser is refused), the address people type in ``core.ui.public_url``, and the proxy in
``core.ipc.trusted_proxies`` (else every visitor shares the proxy's address). Each is added to
what is listed, nothing is taken away. The running daemon applies all three at once.
"""

from __future__ import annotations

import re
from typing import Any

from ...cli.config_edit import run_edit
from ...cli.render import tr, write_error, write_line
from ...config.editor import ConfigEditError
from ...constants import TAG_NOTE, ExitCode
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ...kernel.client_origin import clean_trusted_proxies
from ...kernel.ipc_hosts import is_ip_literal, is_loopback_host
from ...said import said
from .addresses import machine_addresses

HOSTS, PROXIES, URL = "core.ipc.allowed_hosts", "core.ipc.trusted_proxies", "core.ui.public_url"
_LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_NAME = re.compile(rf"(?=.{{1,253}}(:|$))(?P<name>{_LABEL}(\.{_LABEL})*)(:(?P<port>\d{{1,5}}))?")


def _read_name(text: str) -> tuple[str, str]:
    """Return (host name, the name with its port for the public address, '' for an address)."""
    wanted = text.strip().lower()
    if is_ip_literal(wanted):
        return wanted.strip("[]"), ""
    found = _NAME.fullmatch(wanted)
    if found is None:
        raise ConfigEditError(
            said("{name} is not a host name", name=repr(text)),
            hint=said("give the name alone, without https:// and without a path"),
        )
    return found["name"], wanted


def _added(listed: Any, *names: str) -> list[str]:
    kept = [str(item).strip() for item in listed or () if str(item).strip()]
    return [*kept, *(name for name in names if name not in kept)]


def _changes(request: CliRequest) -> dict[str, Any]:
    config = request.context.config
    name, public = _read_name(str(request.option("name") or ""))
    listed = config.get_list(HOSTS, []) or []
    # the first listed name closes the door to every other one, this machine's addresses included
    before = () if listed else tuple(machine_addresses())
    sets: dict[str, Any] = {HOSTS: _added(listed, *before, name)}
    if public:
        sets[URL] = f"{'http' if request.flag('http') else 'https'}://{public}"
    if proxy := str(request.option("proxy") or "").strip():
        try:
            clean_trusted_proxies([proxy])
        except ValueError:
            raise ConfigEditError(
                said("{proxy} is not an IP address or a network", proxy=repr(proxy))
            ) from None
        sets[PROXIES] = _added(config.get(PROXIES, []), proxy)
    return sets


def _domain_command(request: CliRequest) -> int:
    try:
        sets = _changes(request)
    except ConfigEditError as exc:
        write_error(exc)
        return int(ExitCode.USAGE_ERROR)
    code = run_edit(request, sets=sets, unsets=[])
    listens = request.context.config.get_str("core.ipc.host", "")
    if code == int(ExitCode.SUCCESS) and is_loopback_host(listens) and not request.flag("as_json"):
        write_line(
            f"{TAG_NOTE} "
            + tr("the daemon listens on this machine only, and there it answers to no other name")
        )
        write_line(f"{TAG_NOTE} " + tr("to open it to the network: {command}", command=_OPEN))
    return code


_OPEN = "kdx config set core.ipc.host 0.0.0.0"


def domain_command(module_name: str) -> CliCommand:
    """Return 'kdx ui domain': allow a name, and set what a proxy in front of it needs."""
    return CliCommand(
        name="domain",
        help="Let people reach the daemon by a name: sets the three keys a domain needs.",
        module_name=module_name,
        handler=_domain_command,
        show_in_wizard=False,
        remote=False,
        danger=True,
        args=(
            CliArgument(("name",), metavar="NAME", help="The name people type, e.g. kdx.lan."),
            CliArgument(
                ("--proxy",), dest="proxy", metavar="ADDRESS", help="The proxy in front of it."
            ),
            CliArgument(
                ("--http",), dest="http", action="store_true", help="The name has no https."
            ),
            CliArgument(
                ("--json",), dest="as_json", action="store_true", help="Emit machine-readable JSON."
            ),
        ),
    )
