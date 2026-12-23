"""The terminal half of one-time sign-in: 'kdx ui' and 'kdx ui link' print a code, never a token.

A running daemon is asked for a code (``POST /api/v1/ui/login-code``, with the discovery
file's token); a daemon this process boots hands one out directly. Without cookie sessions
(``core.ipc.ui_token_cookie: false``) the plain address is printed and the page asks for a
token, which is still never put into an address.
"""

from __future__ import annotations

import urllib.parse
from collections.abc import Sequence
from typing import Any

from ...cli.render import print_key_values, write_line
from ...config.ui_fields import CONSOLE_PAGE
from ...constants import TAG_NOTE, ExitCode
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ...kernel.ipc import DISCOVERY_NAME, IpcDiscovery
from ...kernel.users import OWNER_NAME
from .caller_rules import refuse_over_rpc
from .front import path_to_open
from .login_link import CODE_SECONDS, LOGIN_CODE_PATH, login_url
from .no_daemon import tell_no_daemon
from .token_session import token_policy


def console_url(discovery: IpcDiscovery, path: str = CONSOLE_PAGE, host: str = "") -> str:
    """Return the address of *path* at *discovery*: no token, no code; *host* replaces its host."""
    url = f"{discovery.base_url()}{path}"
    if not host:
        return url
    parts = urllib.parse.urlsplit(url)
    netloc = f"[{host}]" if ":" in host else host
    return urllib.parse.urlunsplit(parts._replace(netloc=f"{netloc}:{parts.port}"))


def daemon_link(
    discovery: IpcDiscovery,
    path: str = CONSOLE_PAGE,
    *,
    user: str = "",
    host: str = "",
    address: str = "",
) -> tuple[str, str]:
    """Return (one-time link, "") from the running daemon, or (plain address, why not).

    The link is built on *address* when given, else on the local address (or *host*).
    """
    address = address or console_url(discovery, path, host)
    try:
        status, body = discovery.request(
            LOGIN_CODE_PATH, method="POST", payload={"user": user} if user else {}
        )
    except OSError as exc:
        return address, str(exc)
    if status == 200 and isinstance(body, dict) and body.get("code"):
        return login_url(address, str(body["code"])), ""
    reason = body.get("error") if isinstance(body, dict) else ""
    return address, str(reason or f"HTTP {status}")


def announce_link(url: str, refusal: str, opened: bool, urls: Sequence[str] = ()) -> None:
    """Print where the console lives (every address in *urls*) and how this link signs in."""
    shown = list(urls) or [url.split("#", 1)[0]]
    print_key_values([("console", shown[0]), *(("", item) for item in shown[1:])])
    if opened:
        return
    if refusal:
        write_line(f"{TAG_NOTE} open this address and sign in with a token ({refusal}):")
    else:
        write_line(f"{TAG_NOTE} open this link within {CODE_SECONDS} s; it signs in once:")
    write_line(url)


USER_ARG = CliArgument(
    ("--user",),
    dest="user",
    metavar="NAME",
    help="Sign in as this user (admin only) [yourself].",
)
HOST_ARG = CliArgument(
    ("--host",),
    dest="host",
    metavar="HOST",
    help="Address the other device reaches this machine by [first address listed].",
)


def fresh_link(request: CliRequest, command: str) -> tuple[str, str, list[str]] | None:
    """Return (link, why not, every address) from the running daemon; None after saying why."""
    refuse_over_rpc(request)
    path = path_to_open(request.context.config, str(request.option("page") or ""))
    if not path:
        return None
    discovery = IpcDiscovery.load(request.context.paths.state_dir / DISCOVERY_NAME)
    if discovery is None or not discovery.is_process_alive():
        tell_no_daemon(request.context.paths.root, command)
        return None
    from .addresses import reachable_for  # addresses builds on console_url above

    host = str(request.option("host") or "")
    urls = (
        [console_url(discovery, path, host)]
        if host
        else reachable_for(request.context, discovery, path)
    )
    url, refusal = daemon_link(
        discovery, path, user=str(request.option("user") or ""), address=urls[0]
    )
    return url, refusal, urls


def _link_command(request: CliRequest) -> int:
    made = fresh_link(request, "ui link")
    if made is None:
        return int(ExitCode.ERROR)
    url, refusal, urls = made
    announce_link(url, refusal, opened=False, urls=urls)
    return int(ExitCode.ERROR) if refusal else int(ExitCode.SUCCESS)


def link_command(module_name: str) -> CliCommand:
    """Return 'kdx ui link': a one-time sign-in link for this or another device."""
    return CliCommand(
        name="link",
        help="Print a one-time sign-in link (valid 60 s) for this or another device.",
        module_name=module_name,
        handler=_link_command,
        show_in_wizard=False,
        args=(
            USER_ARG,
            HOST_ARG,
            CliArgument(
                ("--page",), dest="page", metavar="PAGE", help="Page under /ui/ [the shell]."
            ),
        ),
    )


def local_link(module: Any, discovery: IpcDiscovery, path: str) -> tuple[str, str]:
    """Return (one-time link, "") from the daemon this process runs, or (address, why not)."""
    address = console_url(discovery, path)
    if not token_policy(module.require_context().config)["cookie"]:
        return address, "cookie sessions are off (core.ipc.ui_token_cookie)"
    return login_url(address, module.login_codes.issue(OWNER_NAME)), ""
