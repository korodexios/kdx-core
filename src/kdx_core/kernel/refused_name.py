"""What a person sees who opened the daemon by a name it does not know.

The refusal itself is one sentence for programs (:mod:`.ipc_hosts`). A browser gets a small page
in the reader's language: what happened, and the one command that lets the name in. Anybody who
reaches the port sees it, and a rebinding page chooses the ``Host``; so it names no path, no
listed name and no machine, repeats the ``Host`` only when it is a plain name, and has nothing
on it that acts.
"""

from __future__ import annotations

import functools
import html
from collections.abc import Mapping
from typing import Any, Final

from .i18n import CORE_DOMAIN, DEFAULT_LOCALE, N_, I18n, accepted_locale, build_i18n

COMMAND: Final[str] = "kdx ui domain"

_TITLE = N_("This address is not set up yet")
_WHAT = N_(
    "The server does not know the name {host}, so it does not answer to it. This protects it "
    "from pages that only pretend to be this server."
)
_RUN = N_("Run this on the server, in the folder of this project:")
_PROXY = N_("If {address} is your proxy (HAProxy, nginx, Caddy), run this instead:")
_PLAIN = N_("Add --http when the address is not https. Then load this page again.")

_HEADERS: Final[tuple[tuple[str, str], ...]] = (
    (
        "Content-Security-Policy",
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'",
    ),
    ("Cache-Control", "no-store"),
)
_STYLE: Final[str] = (
    ":root{color-scheme:light dark}"
    "body{font:16px/1.5 system-ui,sans-serif;max-width:42rem;margin:12vh auto;padding:0 1rem}"
    "pre{padding:.75rem 1rem;border:1px solid;border-radius:6px;white-space:pre-wrap;"
    "overflow-wrap:anywhere;user-select:all}"
)


class RefusedName(str):
    """The refusal of a ``Host``, with the name for the command ('' when it is not plain)."""

    __slots__ = ("name",)
    name: str


def refused_name(text: str, name: str) -> RefusedName:
    """Return *text* as the refusal of the plain host *name* ('' when it is not plain)."""
    refusal = RefusedName(text)
    refusal.name = name
    return refusal


def command_for(name: str, proxy: str = "") -> str:
    """Return the command that lets *name* in, behind *proxy* when one is given."""
    return f"{COMMAND} {name or 'NAME'}" + (f" --proxy {proxy}" if proxy else "")


@functools.lru_cache(maxsize=16)  # one per language there is a catalogue for
def _words(locale: str) -> I18n:
    return build_i18n(locale)


def _page(name: str, peer: str, language: str) -> bytes:
    known = _words(DEFAULT_LOCALE).locales(CORE_DOMAIN)
    locale = accepted_locale(language, known) or DEFAULT_LOCALE
    words = _words(locale)

    def say(text: str, **fields: str) -> str:
        return html.escape(words.translate(text, **fields))

    def command(proxy: str = "") -> str:
        return f"<pre>{html.escape(command_for(name, proxy))}</pre>"

    title = say(_TITLE)
    parts = [f"<h1>{title}</h1>", f"<p>{say(_WHAT, host=name or '?')}</p>"]
    parts += [f"<p>{say(_RUN)}</p>", command()]
    if peer:
        parts += [f"<p>{say(_PROXY, address=peer)}</p>", command(peer)]
    parts.append(f"<p>{say(_PLAIN)}</p>")
    head = (
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}</title><style>{_STYLE}</style>"
    )
    body = "\n".join(parts)
    return (
        f'<!doctype html>\n<html lang="{html.escape(locale)}"><head>{head}</head>\n'
        f"<body>\n{body}\n</body></html>\n"
    ).encode()


def refusal_page(
    refusal: str, peer: str, headers: Mapping[str, str] | Any, method: str
) -> tuple[bytes, str, tuple[tuple[str, str], ...]] | None:
    """Return (body, media type, headers) for a browser that opens a refused name, or None."""
    wants = "text/html" in str(headers.get("Accept") or "").lower()
    if not isinstance(refusal, RefusedName) or method not in ("GET", "HEAD") or not wants:
        return None
    body = _page(refusal.name, peer, str(headers.get("Accept-Language") or ""))
    return body, "text/html; charset=utf-8", _HEADERS


def refusal_hint(refusal: str, peer: str) -> str:
    """Return what a program is told beside the refusal."""
    if isinstance(refusal, RefusedName):
        behind = command_for(refusal.name, peer)
        return f"if {peer} is your proxy: {behind}; add --http when the address is not https"
    return (
        "call the control plane from the CLI, curl, or a page the daemon serves itself; "
        "list a separate web app's origin in core.ipc.cors_origins"
    )


__all__ = ["RefusedName", "command_for", "refusal_hint", "refusal_page", "refused_name"]
