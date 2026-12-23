"""What 'kdx doctor' says about pages: the proxy, words nobody translates, a page nobody serves."""

from __future__ import annotations

import json
from pathlib import Path

from ...kernel.context import CoreContext
from ...kernel.contract import ModuleState
from ...kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity
from ...kernel.proxy_advice import proxy_checks


def console_checks(context: CoreContext | None, module: str) -> tuple[DiagnosticCheck, ...]:
    """Return what 'kdx doctor' says about the console and the project's own pages."""
    if context is None:
        return ()
    return (
        *proxy_checks(context.config, module),
        *_domain_checks(context),
        *_page_checks(context, module),
    )


def _is_built(web: Path) -> bool:
    """Return True when web/index.html is a source that a build turns into the page."""
    try:
        scripts = json.loads((web / "package.json").read_text(encoding="utf-8"))["scripts"]
        return "build" in scripts
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _page_checks(context: CoreContext, module: str) -> list[DiagnosticCheck]:
    """Note a static web/index.html no module serves: another server's page gets a 403."""
    web = Path(context.paths.root).resolve() / "web"
    serves = context.config.get_bool("core.ipc.static", True)  # turned off: nobody is meant to
    if not serves or not (web / "index.html").is_file() or _is_built(web):
        return []
    mounts = context.registry.static_dirs() if context.registry is not None else []
    for mount in mounts:
        served = Path(mount.directory).resolve()
        if served.is_relative_to(web) or web.is_relative_to(served):
            return []
    return [
        DiagnosticCheck(
            name="page-not-served",
            message="web/index.html is served by no module; opened from a server of its own, the "
            "control plane answers it 403",
            hint="to serve it at /app/: move web/ aside, run 'kdx ui add static', then put your "
            "page back into web/",
            module=module,
        )
    ]


def _domain_checks(context: CoreContext) -> list[DiagnosticCheck]:
    """Name each [ui] table whose i18n domain has no catalogue folder: it stays English."""
    known = context.i18n.domains()
    checks: list[DiagnosticCheck] = []
    for record in context.registry.active() if context.registry is not None else []:
        declared = record.spec.metadata.get("ui")
        domain = str(declared.get("i18n") or "").strip() if isinstance(declared, dict) else ""
        started = getattr(record.module, "state", None) is not ModuleState.NEW
        if not domain or domain in known or not started:  # init() is where a module registers one
            continue
        message = f"[ui] i18n of module {record.spec.name} names an unknown message domain: "
        checks.append(
            DiagnosticCheck(
                name="message-domain",
                message=message + repr(domain),
                severity=DiagnosticSeverity.WARNING,
                hint=f"known: {', '.join(sorted(known))}; its texts stay as written",
                module=record.spec.name,
            )
        )
    return checks


__all__ = ["console_checks"]
