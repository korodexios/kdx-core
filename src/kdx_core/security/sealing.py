"""Move config secrets between kdx.local.yml and kdx.local.vault, as the level wants.

'kdx config set' and the web console seal a secret through :func:`seal_plan`; 'kdx secrets
seal|unseal' and a change of ``core.security.level`` (:func:`prepare`) move the ones
already written with :func:`seal_local` and :func:`unseal_local`. Every move writes the
vault first and the YAML second, so a crash in between leaves the value in both places,
never in neither.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from ..config.editor import EditPlan, write_local
from ..config.layered import is_secret_key
from ..config.loaders import load_config_file
from .level import DEFAULT_LEVEL, LEVEL_KEY, POLICIES
from .vault import VAULT_NAME, Vault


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


def prepare(plan: EditPlan, local_file: Path, sealed: bool) -> EditPlan:
    """Return the part of *plan* for kdx.local.yml once the secrets went where they belong.

    A change of core.security.level first moves the secrets already written (seal or
    unseal), before the new level is saved: when the vault does not open, nothing changes.
    """
    level = plan.sets.get(LEVEL_KEY)
    if level is not None:
        wanted = POLICIES.get(str(level), POLICIES[DEFAULT_LEVEL]).seal_secrets
        if wanted and not sealed:
            seal_local(local_file)
        elif sealed and not wanted:
            unseal_local(local_file)
        sealed = wanted
    return seal_plan(plan, local_file.parent / VAULT_NAME) if sealed else plan


def clear_secrets(local_file: Path) -> dict[str, Any]:
    """Return the secret keys kdx.local.yml holds in clear text, with their values."""
    if not local_file.is_file() or local_file.suffix.lower() not in (".yml", ".yaml"):
        return {}
    values = load_config_file(local_file)
    return {key: value for key, value in values.items() if is_secret_key(key)}


def seal_local(local_file: Path) -> list[str]:
    """Move every clear-text secret of kdx.local.yml into the vault; return their keys."""
    found = clear_secrets(local_file)
    if found:
        Vault(local_file.parent / VAULT_NAME).put(found)
        write_local(local_file, EditPlan({}, tuple(found), {}))
    return sorted(found)


def unseal_local(local_file: Path) -> list[str]:
    """Move every sealed secret back into kdx.local.yml in clear text (level basic)."""
    vault = Vault(local_file.parent / VAULT_NAME)
    opened = vault.values()
    if opened:
        write_local(local_file, EditPlan(opened, (), {}))
        vault.remove(list(opened))
    return sorted(opened)
