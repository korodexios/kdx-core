"""The page's language for a module route, and a module's words in it (proposal 012).

A module route does not receive a locale; it asks::

    locale = request_locale(context, request, "library")
    return {"note": translate("Not on the shelf", "library", locale, context)}

``request_locale`` lets the person decide: ``?locale=`` first, then the request's
``Accept-Language`` matched against the locales *domain* has a catalogue for (the shell sends
the person's page language there), then a ``core.locale`` that someone set (not ``auto``) as the
default for people who sent nothing usable, else the chassis language. ``translate`` returns the
source text when nothing translates it; a catalogue edited on disk is read again.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

from ..config.layered import ConfigSource
from .i18n import AUTO_LOCALE, I18n, accepted_locale, locale_chain, normalize_locale

if TYPE_CHECKING:
    from .context import CoreContext
    from .ipc import IpcRequest


def accept_language(request: IpcRequest) -> str:
    """Return the request's ``Accept-Language`` header, whatever its spelling, or ''."""
    headers = request.headers or {}
    return next((str(v) for k, v in headers.items() if k.lower() == "accept-language"), "")


def request_locale(context: CoreContext, request: IpcRequest, domain: str) -> str:
    """Return the language to answer *request* in (see the module docstring for the order)."""
    asked = normalize_locale((request.query.get("locale") or [""])[0])
    if asked:
        return asked
    header = accept_language(request)
    if header.strip():
        found = accepted_locale(header, context.i18n.locales(domain))
        if found:
            return found
    configured = context.config.get_str("core.locale", AUTO_LOCALE).strip().lower()
    if context.config.source_of("core.locale") not in (None, ConfigSource.DEFAULT) and (
        configured != AUTO_LOCALE
    ):
        return normalize_locale(configured) or context.i18n.locale
    return context.i18n.locale


def translate(message: str, domain: str, locale: str, context: CoreContext) -> str:
    """Return *message* from the catalogue of *domain* in *locale* (the source when missing).

    *context* names where the domain's catalogues are; a domain nobody registered, or a
    locale without a catalogue, leaves the message as written.
    """
    directory = context.i18n.domains().get(domain)
    if directory is None:
        return message
    return _view(domain, locale, directory).translate(message, domain=domain)


_VIEWS: dict[tuple[object, ...], I18n] = {}
_VIEWS_LOCK = threading.Lock()
_VIEWS_MAX = 64


def _stamp(domain: str, locale: str, directory: Path) -> tuple[object, ...]:
    """Return what identifies the catalogue files of *locale* now: their paths, mtimes and sizes."""
    stamp: list[object] = []
    for code in locale_chain(locale):
        for path in (
            directory / code / f"{domain}.po",
            directory / code / "LC_MESSAGES" / f"{domain}.po",
        ):
            try:
                seen = path.stat()
                stamp.append((str(path), seen.st_mtime_ns, seen.st_size))
            except OSError:
                continue
    return tuple(stamp)


def _view(domain: str, locale: str, directory: Path) -> I18n:
    """Return the translator of *domain* in *locale*; parsed again only when a catalogue changed."""
    key = (domain, locale, str(directory), _stamp(domain, locale, directory))
    with _VIEWS_LOCK:
        view = _VIEWS.get(key)
        if view is None:
            view = I18n(locale)
            view.register(domain, directory)
            if len(_VIEWS) >= _VIEWS_MAX:
                _VIEWS.clear()
            _VIEWS[key] = view
        return view
