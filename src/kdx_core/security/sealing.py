"""Move config secrets between kdx.local.yml and kdx.local.vault, as the level wants.

'kdx config set' and the web console seal a secret through :func:`seal_plan`; 'kdx secrets
seal|unseal' and a change of ``core.security.level`` (:func:`prepare`) move the ones
already written with :func:`seal_local` and :func:`unseal_local`. Every move writes the
vault first and the YAML second, so a crash in between leaves the value in both places,
never in neither.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..config.editor import ConfigEditError, EditPlan, load_local, write_local
from ..config.layered import ConfigSource
from ..config.loaders import load_config_file
from ..config.secret_names import is_secret_key
from ..config.yaml_lines import comments
from ..exceptions import LockTimeoutError
from .level import DEFAULT_LEVEL, LEVEL_KEY, POLICIES
from .vault import VAULT_NAME, Vault

EDIT_SECONDS = 15.0


def seal_plan(plan: EditPlan, vault_file: Path) -> EditPlan:
    """Seal the plan's secret sets into the vault; return the rest for kdx.local.yml.

    A sealed secret is also removed from the YAML, so an older clear copy cannot shadow it.
    """
    secret = {key for key in (*plan.sets, *plan.unsets) if plan.declared[key].secret}
    if not secret:
        return plan
    vault = Vault(vault_file)
    vault.put({key: value for key, value in plan.sets.items() if key in secret})
    vault.remove([key for key in plan.unsets if key in secret])
    rest = {key: value for key, value in plan.sets.items() if key not in secret}
    return replace(
        plan,
        sets=rest,
        unsets=tuple(dict.fromkeys((*plan.unsets, *(key for key in plan.sets if key in secret)))),
    )


@contextlib.contextmanager
def editing(paths: Any) -> Iterator[None]:
    """Hold the one lock under which the local layer and the vault change together.

    Both are read, changed and written back, so a second process (or the console beside a
    terminal) in between would lose what the first one wrote.
    """
    try:
        lock = paths.lock("config-edit", timeout=EDIT_SECONDS, metadata={"job": "config edit"})
    except LockTimeoutError as exc:
        raise ConfigEditError("the settings are being changed by another process") from exc
    except OSError as exc:
        raise ConfigEditError(
            f"{exc.filename or 'the lock of the settings'} cannot be opened: {exc.strerror or exc}",
            hint="give it back to the account that runs the project (was a command run with sudo?)",
        ) from exc
    with lock:
        yield


def _has_comments(path: Path) -> bool:
    return path.is_file() and bool(comments(path.read_text(encoding="utf-8", errors="replace")))


def save_edit(
    chassis: Any, local_file: Path, plan: EditPlan, sealed: bool
) -> tuple[list[str], bool]:
    """Write *plan*: secrets to the vault, the rest to *local_file*.

    Returns the removed keys, and whether the comments of the file had to go.
    """
    below = chassis.config.values_of(ConfigSource.FILE).get(LEVEL_KEY, DEFAULT_LEVEL)
    with editing(chassis.paths):
        commented = _has_comments(local_file)
        removed = write_local(local_file, prepare(plan, local_file, sealed, below=str(below)))
        return removed, commented and not _has_comments(local_file)


def prepare(
    plan: EditPlan, local_file: Path, sealed: bool, *, below: str = DEFAULT_LEVEL
) -> EditPlan:
    """Return the part of *plan* for kdx.local.yml once the secrets went where they belong.

    A change of core.security.level first moves the secrets already written (seal or
    unseal), before the new level is saved: when the vault does not open, nothing changes.
    *below* is the level that applies once the local layer no longer names one.
    """
    load_local(local_file)  # refused here, before the vault changes
    level = plan.sets.get(LEVEL_KEY, below if LEVEL_KEY in plan.unsets else None)
    if level is not None:
        wanted = POLICIES.get(str(level).strip().lower(), POLICIES[DEFAULT_LEVEL]).seal_secrets
        if wanted and not sealed:
            seal_local(local_file)
        elif sealed and not wanted:
            unseal_local(local_file)
        sealed = wanted
    return seal_plan(plan, local_file.parent / VAULT_NAME) if sealed else plan


def clear_secrets(local_file: Path) -> dict[str, Any]:
    """Return the secret keys kdx.local.yml holds in clear text, with their values."""
    if not local_file.is_file():
        return {}
    values = load_config_file(local_file)
    return {key: value for key, value in values.items() if is_secret_key(key)}


def seal_local(local_file: Path) -> list[str]:
    """Move every clear-text secret of kdx.local.yml into the vault; return their keys."""
    found = clear_secrets(local_file)
    if found:
        load_local(local_file)  # a file the editor leaves alone (JSON) is refused first
        Vault(local_file.parent / VAULT_NAME).put(found)
        write_local(local_file, EditPlan({}, tuple(found), {}))
    return sorted(found)


def unseal_local(local_file: Path) -> list[str]:
    """Move every sealed secret back into kdx.local.yml in clear text (level basic)."""
    vault = Vault(local_file.parent / VAULT_NAME)
    opened = vault.values()
    if opened:
        load_local(local_file)
        write_local(local_file, EditPlan(opened, (), {}), private=True)
        vault.remove(list(opened))
    return sorted(opened)
