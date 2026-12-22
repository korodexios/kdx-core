"""A public address without a trusted proxy: every visitor shares the proxy's address.

With ``core.ui.public_url`` set and ``core.ipc.trusted_proxies`` empty, the daemon sees every
request come from the proxy and believes no forwarding header, so all visitors share one
client address and one sign-in throttle: a few wrong passwords from anyone make everyone wait.
``kdx config set`` says so when it writes either key, and ``kdx doctor`` reports it.
"""

from __future__ import annotations

from typing import Any

from .diagnostics import DiagnosticCheck, DiagnosticSeverity
from .i18n import N_

FIX_COMMAND = "kdx config set core.ipc.trusted_proxies 127.0.0.1"
SHARED_ADDRESS = N_(
    "core.ui.public_url is set but core.ipc.trusted_proxies is empty: every visitor reaches "
    "the daemon from the proxy's address and shares one sign-in throttle, so a few wrong "
    "passwords from anyone make everyone wait"
)
FIX = N_("fix: {command} (the proxy's own address when it runs on another machine)")


def shares_one_address(public_url: Any, trusted: Any) -> bool:
    """True when a public URL is declared but no proxy is trusted (a non-list counts empty)."""
    if not str(public_url or "").strip():
        return False
    entries = trusted if isinstance(trusted, list | tuple) else []
    return not any(str(item).strip() for item in entries)


def proxy_checks(config: Any, module: str) -> tuple[DiagnosticCheck, ...]:
    """Return the 'kdx doctor' warning for *config*, or nothing when the proxy keys agree."""
    if config is None:
        return ()
    public_url = config.get_str("core.ui.public_url", "")
    if not shares_one_address(public_url, config.get("core.ipc.trusted_proxies", [])):
        return ()
    return (
        DiagnosticCheck(
            name="trusted_proxies",
            message=SHARED_ADDRESS,
            severity=DiagnosticSeverity.WARNING,
            hint=FIX.format(command=FIX_COMMAND),
            module=module,
        ),
    )
