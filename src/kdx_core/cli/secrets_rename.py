"""'kdx secrets move|rekey': sealed secrets after a setting or the project folder was renamed.

An entry of the vault opens only under the name of its setting, and the vault only with the
master key named after the project folder. Both commands seal again; no value is shown.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..config.secret_names import is_secret_key
from ..constants import TAG_NOTE, TAG_OK
from ..kernel.cli_contract import CliArgument, CliCommand, CliHandler
from ..security import keystore
from ..security.keystore import project_key_name
from ..security.vault import Vault, VaultError
from .render import tr, write_line

_KEY = re.compile(r"[\w-]+(\.[\w-]+)+")


def rename_commands(on_move: CliHandler, on_rekey: CliHandler) -> tuple[CliCommand, ...]:
    """Return 'kdx secrets move' and 'kdx secrets rekey'."""
    return (
        CliCommand(
            name="move",
            help="Seal a secret again under the new name of its setting.",
            handler=on_move,
            group="core",
            args=(
                CliArgument(("old",), metavar="OLD.KEY", help="The name it is sealed under now."),
                CliArgument(("new",), metavar="NEW.KEY", help="The new name of the setting."),
            ),
        ),
        CliCommand(
            name="rekey",
            help="Move the vault to the master key of this folder, after it was renamed.",
            handler=on_rekey,
            group="core",
        ),
    )


def move(vault: Vault, old: str, new: str) -> int:
    """Seal the secret *old* under *new*."""
    if _KEY.fullmatch(new) is None:
        raise VaultError(f"{new!r} is not a setting such as modules.shop.api_key")
    if not is_secret_key(new):
        raise VaultError(
            f"{new} is not a secret: its value would be shown",
            hint="name it like one (token, password, api_key) or declare it secret=True",
        )
    vault.move(old, new)
    write_line(f"{TAG_OK} " + tr("{old} is now {new}, still sealed", old=old, new=new))
    return 0


def rekey(vault: Vault, root: Path) -> int:
    """Move the vault to the master key named after the project folder *root*."""
    wanted = project_key_name(root)
    if not vault.sealed_keys():
        write_line(f"{TAG_NOTE} " + tr("nothing is sealed, so there is nothing to move"))
        return 0
    before = vault.key_name()
    if before == wanted:
        write_line(f"{TAG_OK} " + tr("the vault already opens with the key '{name}'", name=wanted))
        return 0
    vault.rekey(wanted)
    write_line(f"{TAG_OK} " + tr("the vault opens with the key '{name}' now", name=wanted))
    old = keystore.locate(before)
    if old is not None:
        write_line(
            f"{TAG_NOTE} "
            + tr("the old key stays in {path}: older copies of the vault need it", path=old.path)
        )
    return 0


__all__ = ["move", "rekey", "rename_commands"]
