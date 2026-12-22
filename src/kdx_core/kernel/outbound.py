"""HTTP requests the chassis sends: never redirected, never proxied on the way to itself.

urllib follows a redirect with the original headers, so a token or a webhook signature
would travel to whatever address the answer names. It also sends '127.0.0.1' through
'http_proxy' unless 'no_proxy' says otherwise. A redirect comes back as the HTTPError of
its status instead.
"""

from __future__ import annotations

import ssl
import urllib.parse
import urllib.request
from typing import Any

from .ipc_hosts import is_loopback_host


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def open_url(
    request: urllib.request.Request, *, timeout: float, context: ssl.SSLContext | None = None
) -> Any:
    """Open *request* like urlopen, without redirects and without a proxy for loopback."""
    handlers: list[urllib.request.BaseHandler] = [_NoRedirect()]
    if is_loopback_host(urllib.parse.urlsplit(request.full_url).hostname or ""):
        handlers.append(urllib.request.ProxyHandler({}))
    if context is not None:
        handlers.append(urllib.request.HTTPSHandler(context=context))
    return urllib.request.build_opener(*handlers).open(request, timeout=timeout)
