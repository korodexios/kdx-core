"""Which language the page speaks, and its messages in it (GET /api/v1/ui/i18n).

The person's own choice (prefs ``settings.locale``, sent as ``?locale=``) wins. Without one, a
``core.locale`` that someone set (file, local file, environment, command line) wins; when it is
only the default or ``auto``, the browser's ``Accept-Language`` picks among the catalogues, so a
person whose browser speaks German sees German on a daemon nobody configured. The chassis
language is the last resort. The route needs no token: the sign-in page needs its words too.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ...config.layered import ConfigSource
from ...kernel import accept_language
from ...kernel.context import CoreContext
from ...kernel.i18n import (
    AUTO_LOCALE,
    I18n,
    accepted_locale,
    normalize_locale,
    parse_po,
)

WEB_DOMAIN = "kdx-web"
WEB_LOCALES_DIR = Path(__file__).resolve().parent / "locales"

__all__ = ["WEB_DOMAIN", "WEB_LOCALES_DIR", "accept_language", "page_locale", "page_messages"]


def page_locale(context: CoreContext, locale: str | None, accept: str) -> str:
    """Return the locale the page should speak (see the module docstring for the order)."""
    chosen = normalize_locale(locale) if locale else ""
    if chosen:
        return chosen
    configured = context.config.get_str("core.locale", AUTO_LOCALE).strip().lower()
    unset = context.config.source_of("core.locale") in (None, ConfigSource.DEFAULT)
    if unset or configured == AUTO_LOCALE:
        view = I18n(context.i18n.locale)
        view.register(WEB_DOMAIN, WEB_LOCALES_DIR)
        chosen = accepted_locale(accept, view.locales(WEB_DOMAIN))
    return chosen or context.i18n.locale


def page_messages(context: CoreContext, locale: str | None, accept: str = "") -> dict[str, Any]:
    """Return ``{locale, locales, messages}`` for the page."""
    view = I18n(page_locale(context, locale, accept))
    view.register(WEB_DOMAIN, WEB_LOCALES_DIR)
    template = WEB_LOCALES_DIR / f"{WEB_DOMAIN}.pot"
    sources = [e.msgid for e in parse_po(template.read_text(encoding="utf-8")) if e.msgid]
    return {
        "locale": view.locale,
        "locales": list(view.locales(WEB_DOMAIN)),
        "messages": {m: view.translate(m, domain=WEB_DOMAIN) for m in sources},
    }
