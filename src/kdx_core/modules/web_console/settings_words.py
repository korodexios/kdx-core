"""The declared settings for the page's form, their words in the language of the page."""

from __future__ import annotations

from typing import Any

from ...cli.config_edit import schema_view
from ...kernel.context import CoreContext
from ...kernel.i18n import CORE_DOMAIN, I18n
from ...kernel.ipc import IpcRequest
from .page_i18n import accept_language, page_locale


def _domains(context: CoreContext) -> dict[str, str]:
    """Return each module's message domain: what its ``[ui]`` names, the core's for a built-in."""
    found: dict[str, str] = {}
    for record in context.registry.ordered() if context.registry is not None else ():
        ui = record.spec.metadata.get("ui")
        own = str(ui.get("i18n") or "") if isinstance(ui, dict) else ""
        found[record.spec.name] = own or (CORE_DOMAIN if record.spec.origin == "builtin" else "")
    return found


def settings_payload(context: CoreContext | None, request: IpcRequest) -> dict[str, Any]:
    """Answer ``?module=&group=&locale=``: every key with value, layer, label and description."""
    if context is None or context.chassis is None:
        return {"keys": []}
    module, group = (request.query.get(name, [""])[0] for name in ("module", "group"))
    rows = schema_view(context.chassis, module=module, group=group)
    locale = request.query.get("locale", [""])[0]
    view = I18n(page_locale(context, locale, accept_language(request)))
    for domain, directory in context.i18n.domains().items():
        view.register(domain, directory)
    domains = _domains(context)
    for row in rows:
        if domain := domains.get(row["module"], CORE_DOMAIN):
            for name in ("label", "description"):
                row[name] = view.translate(row[name], domain=domain) if row[name] else ""
    return {"keys": rows}
