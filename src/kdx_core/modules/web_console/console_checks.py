"""What 'kdx doctor' says about the console: its proxy, and pages whose words nobody translates."""

from __future__ import annotations

from ...kernel.context import CoreContext
from ...kernel.contract import ModuleState
from ...kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity
from ...kernel.proxy_advice import proxy_checks


def console_checks(context: CoreContext | None, module: str) -> tuple[DiagnosticCheck, ...]:
    """Return what 'kdx doctor' says about the console: the proxy, then the words of its pages."""
    if context is None:
        return ()
    return (*proxy_checks(context.config, module), *_domain_checks(context))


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
