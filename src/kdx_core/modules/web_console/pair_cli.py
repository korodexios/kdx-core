"""'kdx ui pair': the one-time sign-in link as a QR code, so a phone signs in by its camera.

The link is the one 'kdx ui link' prints: one use, 60 seconds, void as soon as the person's
token or password changes. Whoever photographs the screen within that minute could use it, so the
code is shown only on request, in a terminal on the daemon's machine.
"""

from __future__ import annotations

import sys
import urllib.parse

from ...cli import qr
from ...cli.render import tr, write_line
from ...constants import TAG_ERROR, TAG_NOTE, ExitCode
from ...kernel.cli_contract import CliCommand, CliRequest
from ...kernel.ipc_hosts import is_loopback_host
from .login_cli import HOST_ARG, USER_ARG, fresh_link
from .login_link import CODE_SECONDS


def _draws_blocks() -> bool:
    """Return True when this terminal can show half blocks (an old Windows code page cannot)."""
    try:
        "\u2580\u2584\u2588".encode(getattr(sys.stdout, "encoding", None) or "ascii")
    except (LookupError, UnicodeEncodeError):
        return False
    return True


def _pair_command(request: CliRequest) -> int:
    made = fresh_link(request, "ui pair")
    if made is None:
        return int(ExitCode.ERROR)
    url, refusal, urls = made
    if refusal:
        write_line(f"{TAG_ERROR} " + tr("no sign-in link: {reason}", reason=refusal))
        return int(ExitCode.ERROR)
    if is_loopback_host(urllib.parse.urlsplit(url).hostname or ""):
        write_line(f"{TAG_ERROR} " + tr("only this machine reaches the daemon, no phone does"))
        write_line(
            f"{TAG_NOTE} "
            + tr("listen on the network (core.ipc.host), or name an address: --host ADDRESS")
        )
        return int(ExitCode.ERROR)
    try:
        drawn = qr.lines(url, blocks=_draws_blocks())
    except ValueError:
        write_line(f"{TAG_ERROR} " + tr("the address is too long for a code; use 'kdx ui link'"))
        return int(ExitCode.ERROR)
    from rich.text import Text  # only this command draws: the others start without it

    from ...cli.ux import UserExperience

    console = UserExperience(request.context.config).console
    for line in drawn:  # painted light on dark, so it reads right on a light terminal too
        console.print(Text(line, style="bright_white on black"), soft_wrap=True)
    write_line(
        f"{TAG_NOTE} "
        + tr(
            "point the phone's camera at it within {seconds} s; it signs in once on {address}",
            seconds=CODE_SECONDS,
            address=urls[0],
        )
    )
    return int(ExitCode.SUCCESS)


def pair_command(module_name: str) -> CliCommand:
    """Return 'kdx ui pair': sign a phone in with its camera."""
    return CliCommand(
        name="pair",
        help="Show a QR code that signs a phone in once (valid 60 s).",
        module_name=module_name,
        handler=_pair_command,
        show_in_wizard=False,
        args=(USER_ARG, HOST_ARG),
    )
