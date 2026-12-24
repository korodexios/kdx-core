"""The settings modules declare now, and the call with which a module changes its own.

A module may declare keys from what it stores: one address or one secret for each row of its
database. So ``config_schema()`` is asked again whenever the keys are listed or edited, once the
module has its context; what it answered at the start may be out of date.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..config.editor import ConfigEditError
from ..config.keys import MODULE_SCOPE
from ..said import said
from .ipc_client import IpcDiscovery
from .ipc_paths import RELOAD_PATH
from .ipc_wire import DISCOVERY_NAME
from .registry import collect_schema

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..config.schema import ConfigSchema
    from .chassis import Chassis
    from .users import Caller


def fresh_schemas(chassis: Chassis) -> dict[str, ConfigSchema]:
    """Return every module's schema; an initialized module is asked for its keys again."""
    for record in chassis.registry.ordered():
        if record.initialized:
            asked = collect_schema(record.module, record.spec.name, chassis.logger)
            record.schema = asked if asked is not None else record.schema
    return chassis.registry.schemas()


def full_names(module: str, *groups: Iterable[str] | None) -> list[str]:
    """Return the keys of *groups* in full; one of *module* gets ``modules.NAME.`` in front."""
    names = [str(key).strip() for group in groups for key in group or ()]
    whole = ("core.", f"{MODULE_SCOPE}.")
    return [
        f"{MODULE_SCOPE}.{module}.{name}" if module and not name.startswith(whole) else name
        for name in names
    ]


def tell_daemon(chassis: Chassis) -> bool:
    """Ask the daemon of this project to read its settings again; False when none answered."""
    found = IpcDiscovery.load(Path(chassis.paths.state_dir) / DISCOVERY_NAME)
    if found is None or not found.is_process_alive():
        return False
    try:
        code, _payload = found.request(RELOAD_PATH, method="POST", timeout=5.0)
    except OSError:
        return False
    return code < 400


def save_settings(
    chassis: Chassis,
    module: str,
    sets: Mapping[str, Any],
    unset: Iterable[str],
    caller: Caller | None,
) -> dict[str, Any]:
    """Write *module*'s own keys as 'kdx config set' would, and have the daemon apply them."""
    from ..cli.config_edit import apply_edits  # the one writer; the CLI builds on the kernel
    from .chassis import ChassisState

    names = [*sets, *unset]
    for name in names:
        if str(name).startswith(("core.", "modules.")):
            raise ConfigEditError(
                said("{module} changes only its own settings, not {key}", module=module, key=name),
                key=str(name),
            )
    here = chassis.state is ChassisState.RUNNING
    report = apply_edits(
        chassis, sets=dict(sets), unsets=list(unset), module=module, reload=here, caller=caller
    )
    report["reloaded"] = here or tell_daemon(chassis)
    return report


__all__ = ["fresh_schemas", "full_names", "save_settings", "tell_daemon"]
