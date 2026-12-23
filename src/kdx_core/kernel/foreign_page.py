"""Is this request sent by a page that is not the daemon's own, for all its headers can tell?

The guard in :mod:`.ipc_hosts` compares the ``Origin`` with the ``Host``. Two cases pass it:

- a page of the same name over plain ``http`` (somebody on the network answers port 80) talks to
  a daemon people reach over ``https``. The scheme is compared only when the daemon knows that it
  is secure: its own TLS, or what a trusted proxy or ``core.ui.public_url`` says. A proxy nobody
  told it about looks like plain ``http``, and an ``https`` origin is then no reason to refuse.
- a write from another site that carries no ``Origin``: a current browser says so itself in
  ``Sec-Fetch-Site``. A read stays open, since a link from another page is one.

An origin listed in ``core.ipc.cors_origins`` is let through; it must still present a token.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .client_origin import request_secure

READS = frozenset({"GET", "HEAD", "OPTIONS"})


def foreign_page(server: Any, peer: str, headers: Mapping[str, str] | Any, method: str) -> str:
    """Return why the request of *peer* must be refused, or ''."""
    origin = str(headers.get("Origin") or "").strip()
    if origin:
        plain = origin.lower().startswith("http://")
        if plain and not server.cors_origin(origin) and request_secure(server, peer, headers):
            return f"Origin {origin!r} is not this control plane's own: that one is https"
        return ""
    if method not in READS and str(headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
        return "a page of another site may not write here (Sec-Fetch-Site: cross-site, no Origin)"
    return ""


__all__ = ["foreign_page"]
