"""Reloading the configuration of a running daemon without ever stopping it.

A typo saved into ``kdx.yml`` must not end the process or leave the caller with a dropped
connection: the daemon keeps the configuration it already has, says why the new one was
refused, and carries on. A reload has two phases: modules may refuse the new view first
(``check_config_reload``), and a module that fails to apply it (``on_config_reload``) undoes
the whole reload, every module included. Reloads come from two threads (the tick loop for
SIGHUP, the control plane for ``POST /api/v1/reload``), so they run one at a time.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

from ..constants import CONFIG_CANDIDATES, DOTENV_NAME, LOCAL_CONFIG_CANDIDATES
from ..exceptions import ConfigurationError, KdxError, part_failures
from ..paths import AppPaths
from ..security.level import policy_for
from .client_origin import clean_public_url, clean_trusted_proxies
from .console_access import console_role
from .contract import ModuleState
from .ipc_hosts import clean_origins
from .request_gate import home_of
from .ui_session import session_limits

if TYPE_CHECKING:
    from ..config.layered import LayeredConfig
    from .chassis import Chassis
    from .ipc import IpcServer

RELOAD_FAILED_EVENT = "core.config.reload_failed"
RELOAD_LOCK = threading.RLock()


def reload_guarded(chassis: Chassis) -> dict[str, Any]:
    """Reload *chassis* once; on a refused configuration keep the old one and say why.

    The summary of a good reload is the one `Chassis.reload_config` returns. A refused one is
    ``{"reloaded": False, "error": ..., "hint": ...}`` and leaves the live configuration,
    the reload counter and every module's view untouched.
    """
    with RELOAD_LOCK:
        try:
            return chassis.reload_config()
        except Exception as caught:  # whatever a broken file raises, the daemon lives on
            exc = caught if isinstance(caught, KdxError) else _unexpected(caught)
            chassis.logger.warning(
                f"configuration reload refused, keeping the running one: {exc.message}"
            )
            chassis.bus.publish(
                RELOAD_FAILED_EVENT, {"error": type(exc).__name__}, source="chassis"
            )
            return {"reloaded": False, "error": exc.message, "hint": exc.hint or ""}


def with_new_files(paths: AppPaths) -> AppPaths:
    """Return *paths* with the settings files that were written after the daemon started.

    Without them a first ``kdx.local.yml`` would be passed over and the reload called a success.
    """

    def found(known: Path | None, names: Sequence[str]) -> Path | None:
        files = (paths.root / name for name in names)
        return known or next((path for path in files if path.is_file()), None)

    config = found(paths.config_file, CONFIG_CANDIDATES)
    local = found(paths.local_config_file, LOCAL_CONFIG_CANDIDATES)
    return replace(
        paths,
        config_file=config,
        local_config_file=None if local == config else local,
        env_file=found(paths.env_file, (DOTENV_NAME,)),
    )


def _unexpected(exc: Exception) -> KdxError:
    name = type(exc).__name__
    return ConfigurationError(f"{name}: {exc}", hint="undo the last change to the settings files")


class IpcLists(TypedDict):
    """The control plane's name lists, as IpcOptions takes them."""

    allowed_hosts: tuple[str, ...]
    cors_origins: tuple[str, ...]
    session_limits: tuple[int, int, int]
    token_sleep_days: int
    front: tuple[tuple[str, ...], str]
    console_role: str
    home: str
    ui_host: str
    ui_port: int


def ipc_lists(config: LayeredConfig) -> IpcLists:
    """Return core.ipc.allowed_hosts cleaned and core.ipc.cors_origins as exact web origins."""
    hosts = config.get_list("core.ipc.allowed_hosts", []) or []
    return {
        "allowed_hosts": tuple(str(item).strip() for item in hosts if str(item).strip()),
        "cors_origins": clean_origins(config.get_list("core.ipc.cors_origins", []) or []),
        "session_limits": session_limits(config),  # the level's idle window, the ttl ceiling
        "token_sleep_days": policy_for(config).token_sleep_days,
        "front": proxy_front(config),
        "console_role": console_role(config),
        "home": home_of(config),
        "ui_host": config.get_str("core.ui.host", "").strip(),
        "ui_port": config.get_int("core.ui.port", 0),
    }


def proxy_front(config: LayeredConfig) -> tuple[tuple[str, ...], str]:
    """Return (core.ipc.trusted_proxies, core.ui.public_url); an unusable value reads as empty.

    The web console reports such a value in the log; here it only must not count as a proxy.
    """
    listed = config.get("core.ipc.trusted_proxies", [])
    try:
        trusted = clean_trusted_proxies(listed if isinstance(listed, list | tuple) else [])
    except ValueError:
        trusted = ()
    try:
        public_url = clean_public_url(config.get_str("core.ui.public_url", ""))
    except ValueError:
        public_url = ""
    return trusted, public_url


def apply_live_ipc(ipc: IpcServer | None, config: LayeredConfig, changed: list[str]) -> None:
    """Move the running control plane to the reloaded names and cookie rule, no restart."""
    if ipc is None:
        return
    if "core.ipc.allowed_hosts" in changed:
        ipc.set_allowed_hosts(ipc_lists(config)["allowed_hosts"])
    if "core.ipc.cors_origins" in changed:
        ipc.set_cors_origins(ipc_lists(config)["cors_origins"])
    if "core.ipc.ui_token_cookie" in changed:
        ipc.set_cookie_auth(config.get_bool("core.ipc.ui_token_cookie", True))
    lists = ipc_lists(config)
    ipc.session_limits, ipc.token_sleep_days = lists["session_limits"], lists["token_sleep_days"]
    ipc.front, ipc.console_role, ipc.home = lists["front"], lists["console_role"], lists["home"]


LIVE_STATES = (ModuleState.INITIALIZED, ModuleState.RUNNING)
"""Modules that take part in a reload; one that never got going cannot block it."""


def _hooks(chassis: Chassis, name: str) -> list[tuple[str, Any]]:
    """Return (module name, hook) for every live module that defines hook *name*."""
    found = []
    for record in chassis.registry.ordered():
        hook = getattr(record.module, name, None)
        if callable(hook) and record.state in LIVE_STATES:
            found.append((record.spec.name, hook))
    return found


def check_modules(chassis: Chassis, config: LayeredConfig) -> None:
    """Phase 1: every module with check_config_reload sees its new view and may refuse it.

    The hook returns None (accept) or a reason (refuse); an exception is a refusal too. One
    refusal ends the reload before anything switched, naming the module and its reason.
    """
    refusals: list[str] = []
    for name, hook in _hooks(chassis, "check_config_reload"):
        try:
            answer = hook(config.child(f"modules.{name}"))
        except part_failures() as exc:
            answer = f"{type(exc).__name__}: {exc}"
        if answer:
            refusals.append(f"{name}: {answer}")
    if refusals:
        raise ConfigurationError(
            "the new configuration was refused - " + "; ".join(refusals),
            hint="fix what the module names and reload again; nothing was changed",
        )


def notify_modules(chassis: Chassis, new: LayeredConfig, old: LayeredConfig) -> int:
    """Phase 2: hand each module its new view; if one fails, hand the old view back to all."""
    done: list[tuple[str, Any]] = []
    for name, hook in _hooks(chassis, "on_config_reload"):
        try:
            hook(new.child(f"modules.{name}"))
        except part_failures() as exc:
            for back_name, back in reversed([*done, (name, hook)]):
                try:
                    back(old.child(f"modules.{back_name}"))
                except part_failures() as again:  # keep restoring the others
                    chassis.logger.error(
                        f"module {back_name} did not take the old view back: "
                        f"{type(again).__name__}: {again}",
                        module=back_name,
                    )
            raise ConfigurationError(
                f"module {name} could not apply the new configuration "
                f"({type(exc).__name__}: {exc}); every module has the previous one again",
                hint=f"see module {name}'s log; the running configuration is unchanged",
            ) from exc
        done.append((name, hook))
    return len(done)


def switch_config(chassis: Chassis, reloaded: LayeredConfig, changed: list[str]) -> dict[str, Any]:
    """Check, switch and notify as one step: a refusal or a failure leaves the old config live."""
    check_modules(chassis, reloaded)
    old = (chassis.config, chassis.reloads, chassis.last_reload)
    record = apply_config_reload(chassis, reloaded, changed)
    try:
        notify_modules(chassis, reloaded, old[0])
    except BaseException:
        _restore(chassis, old, changed)
        raise
    for module in chassis.registry.ordered():  # a check may read what the reload changed
        module.forget_checks()
    return record


def _restore(chassis: Chassis, old: tuple[LayeredConfig, int, Any], changed: list[str]) -> None:
    """Put back the config, the reload counter and record, the log level and the IPC lists."""
    chassis.config = chassis.context.config = old[0]
    chassis.reloads, chassis.last_reload = old[1], old[2]
    if "core.log.level" in changed:
        chassis._apply_log_level(old[0].get_str("core.log.level"))
    apply_live_ipc(chassis.ipc, old[0], changed)


def apply_config_reload(
    chassis: Chassis, reloaded: LayeredConfig, changed: list[str]
) -> dict[str, Any]:
    """Move *chassis* to *reloaded* and return the reload record it installed.

    A refusal part-way rolls every applied step back: the new view goes live only
    when no step can still refuse it, and a failure part-way through (log level,
    control plane) undoes the config, the reload counter and the log level, so a
    refused reload leaves the running daemon untouched.
    """
    old = (chassis.config, chassis.reloads, chassis.last_reload)
    try:
        chassis.config = chassis.context.config = reloaded
        chassis.reloads += 1
        record = {
            "reloads": chassis.reloads,
            "changed": changed,
            "keys": len(reloaded.as_dict()),
            "at": time.time(),
        }
        chassis.last_reload = record
        if "core.log.level" in changed:
            chassis._apply_log_level(reloaded.get_str("core.log.level"))
        apply_live_ipc(chassis.ipc, reloaded, changed)
    except BaseException:  # Ctrl+C or SystemExit half-way must not leave half a reload
        _restore(chassis, old, changed)
        raise
    return record


def serve_reload_request(chassis: Chassis) -> dict[str, Any] | None:
    """Serve a pending SIGHUP reload; None when none is pending.

    The flag is cleared first: a request that arrives while the files are being read is about
    a later change, and gets a reload of its own.
    """
    if not chassis.signals.reload_requested:
        return None
    chassis.signals.clear_reload()
    return reload_guarded(chassis)
