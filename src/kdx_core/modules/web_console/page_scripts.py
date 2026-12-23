"""The scripts a page of the project may use without a build: the client, and Markdown.

``GET /api/v1/ui/client.js`` is an ES module with what every page repeats (the embed handshake, a
refused token that is dropped, sign-in, running a command); ``GET /api/v1/ui/markdown.js`` draws a
text nobody has checked as DOM nodes. Both are files anyone may read, like ``ui.css``: they hold no
secret, and the page asks for them before anybody has signed in.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from ...kernel.ipc import IpcRequest, IpcResponse, IpcRoute

SCRIPTS: Final[dict[str, str]] = {
    "/api/v1/ui/client.js": "the daemon's client for a page without a build (an ES module)",
    "/api/v1/ui/markdown.js": "Markdown drawn as DOM nodes, never as HTML (kdxMarkdown.draw)",
}
_STATIC: Final[Path] = Path(__file__).with_name("static")
_TYPE: Final[str] = "text/javascript; charset=utf-8"


def _serve(request: IpcRequest) -> IpcResponse:
    body = (_STATIC / request.path.rsplit("/", 1)[-1]).read_bytes()
    return IpcResponse(body, _TYPE, headers=(("Cache-Control", "no-cache"),))


def page_scripts(module: str) -> tuple[IpcRoute, ...]:
    """Return the routes of the two scripts, served by *module*."""
    return tuple(
        IpcRoute(
            path=path,
            handler=_serve,
            module=module,
            auth=False,
            content_type=_TYPE,
            summary=f"{summary}; no token needed",
        )
        for path, summary in SCRIPTS.items()
    )
