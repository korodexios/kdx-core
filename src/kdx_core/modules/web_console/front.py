"""Which page 'kdx ui' leads to, and the console's page itself (``core.ui.console``).

With ``core.ui.console: false`` the project shows its own pages only: ``/ui/`` is not served, and
every printed address and sign-in link leads to ``core.ui.home``. Nothing else goes away. The
themes, the ready parts, signing in, preferences and the routes a page or the terminal reads stay
under the roles they had (``core.modules.disabled: [web_console]`` is what removes them all).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Final

from ...cli.render import tr, write_line
from ...config.ui_fields import CONSOLE_KEY, CONSOLE_PAGE, console_on, front_page
from ...constants import TAG_ERROR, TAG_NOTE
from ...kernel.ipc import IpcStaticMount

STATIC_DIR: Final[Path] = Path(__file__).resolve().parent / "static"
SHELL_PAGE: Final[str] = "shell.html"
FRONTENDS: Final[dict[str, str]] = {"shell": SHELL_PAGE, "console": SHELL_PAGE}
"""Since 0.9.0 both names serve the one shell."""


def shell_mounts(config: Any, frontend: str) -> tuple[IpcStaticMount, ...]:
    """Return the mount of the console's files, none while the console is off.

    The files hold no secret, so they need no token.
    """
    if not console_on(config):
        return ()
    page = FRONTENDS.get(frontend, SHELL_PAGE)
    prefix = CONSOLE_PAGE.rstrip("/")
    return (IpcStaticMount(prefix, directory=STATIC_DIR, console=True, index_names=(page,)),)


def page_path(config: Any, page: str = "") -> str:
    """Return the path of *page* under the front page, '' when there is no front page."""
    front = front_page(config)
    return f"{front.rstrip('/')}/{page}" if front and page else front


def path_to_open(config: Any, page: str = "", *, shell: bool = False) -> str:
    """Return the path to send a browser to; '' after saying why there is none.

    *shell* asks for the console itself, not for the project's page in its place.
    """
    path = page_path(config, page)
    if path and not (shell and not console_on(config)):
        return path
    write_line(f"{TAG_ERROR} " + tr("the console is off ({key}: false)", key=CONSOLE_KEY))
    if path:
        write_line(f"{TAG_NOTE} " + tr("'kdx ui' opens the project's own page: {path}", path=path))
    else:
        command = "kdx config set core.ui.home /app/"
        write_line(
            f"{TAG_NOTE} " + tr("say which page of yours opens instead: {command}", command=command)
        )
    return ""


def tell_account_command() -> None:
    """At the first start without any page: say how the first account is made in the terminal."""
    line = tr("first account: {command}", command="kdx users add NAME --role admin --password")
    write_line(f"{TAG_NOTE} {line}", stream=sys.stderr, raw=True)


__all__ = [
    "FRONTENDS",
    "SHELL_PAGE",
    "STATIC_DIR",
    "page_path",
    "path_to_open",
    "shell_mounts",
    "tell_account_command",
]
