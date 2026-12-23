"""'kdx secrets': see and move the config secrets sealed in kdx.local.vault.

'kdx config set' already seals a secret at standard and strict; these commands handle the
rest: 'seal' moves secrets written into kdx.local.yml by hand, 'unseal' moves them back
(what level basic does), 'move' and 'rekey' follow a renamed setting or project folder, 'reset'
starts over when the master key is lost.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, cast

from ..config.editor import ConfigEditError
from ..constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ..kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ..security import keystore
from ..security.keystore import KeyStoreError
from ..security.sealing import clear_secrets, editing, seal_local, unseal_local
from ..security.vault import VAULT_NAME, Vault, VaultError
from .config_edit import local_file
from .render import dump_json, print_table, tr, write_line
from .secrets_rename import move, rekey, rename_commands

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..kernel.chassis import Chassis

_JSON = CliArgument(("--json",), dest="as_json", action="store_true", help="Emit JSON.")


def secrets_command() -> CliCommand:
    """Return the 'kdx secrets' command group."""
    return CliCommand(
        name="secrets",
        help="See and move the config secrets kept encrypted in kdx.local.vault.",
        group="core",
        subcommands=(
            CliCommand(
                name="list",
                help="List sealed and clear-text secret keys (no values).",
                handler=_list,
                group="core",
                args=(_JSON,),
            ),
            CliCommand(
                name="seal",
                help="Move clear-text secrets from kdx.local.yml into the vault.",
                handler=_seal,
                group="core",
            ),
            CliCommand(
                name="unseal",
                help="Move sealed secrets back into kdx.local.yml in clear text.",
                handler=_unseal,
                group="core",
            ),
            *rename_commands(_move, _rekey),
            CliCommand(
                name="reset",
                help="Delete the vault when its master key is lost; set "
                "the secrets again afterwards.",
                handler=_reset,
                group="core",
                args=(
                    CliArgument(
                        ("--confirm",),
                        dest="confirm",
                        action="store_true",
                        help="Really delete it.",
                    ),
                ),
            ),
        ),
    )


def _chassis(request: CliRequest) -> Chassis:
    chassis = request.options.get("chassis") or getattr(request.context, "chassis", None)
    if chassis is None:
        raise RuntimeError("secrets commands require a chassis bound to the request")
    return cast("Chassis", chassis)


def _run(request: CliRequest, act: Callable[[Chassis], int]) -> int:
    try:
        return act(_chassis(request))
    except (VaultError, KeyStoreError, ConfigEditError) as exc:
        write_line(f"{TAG_ERROR} {exc.args[0]}")
        if exc.hint:
            write_line(f"{TAG_NOTE} {exc.hint}")
        return int(ExitCode.ERROR)


def _list(request: CliRequest) -> int:
    def act(chassis: Chassis) -> int:
        path = local_file(chassis)
        vault = Vault(path.parent / VAULT_NAME)
        found = keystore.locate(vault.key_name())
        rows = [[key, "sealed"] for key in vault.sealed_keys()]
        rows += [[key, "clear text"] for key in sorted(clear_secrets(path))]
        if request.flag("as_json"):
            dump_json(
                {
                    "vault": str(vault.path),
                    "store": found.store if found else None,
                    "keys": [{"key": key, "state": state} for key, state in rows],
                }
            )
            return 0
        if rows:
            print_table(rows, headers=("key", "state"))
        write_line(
            f"{TAG_NOTE} "
            + tr(
                "vault {path}, master key {store}",
                path=vault.path,
                store=found.store if found else "-",
            )
        )
        return 0

    return _run(request, act)


def _seal(request: CliRequest) -> int:
    def act(chassis: Chassis) -> int:
        with editing(chassis.paths):
            moved = seal_local(local_file(chassis))
        write_line(f"{TAG_OK} " + tr("{count} secret(s) sealed", count=len(moved)))
        return 0

    return _run(request, act)


def _unseal(request: CliRequest) -> int:
    def act(chassis: Chassis) -> int:
        with editing(chassis.paths):
            moved = unseal_local(local_file(chassis))
        write_line(f"{TAG_OK} " + tr("{count} secret(s) back in clear text", count=len(moved)))
        return 0

    return _run(request, act)


def _move(request: CliRequest) -> int:
    def act(chassis: Chassis) -> int:
        with editing(chassis.paths):
            vault = Vault(local_file(chassis).parent / VAULT_NAME)
            return move(vault, str(request.option("old")), str(request.option("new")))

    return _run(request, act)


def _rekey(request: CliRequest) -> int:
    def act(chassis: Chassis) -> int:
        with editing(chassis.paths):
            path = local_file(chassis)
            return rekey(Vault(path.parent / VAULT_NAME), path.parent)

    return _run(request, act)


def _reset(request: CliRequest) -> int:
    def act(chassis: Chassis) -> int:
        vault = local_file(chassis).parent / VAULT_NAME
        if not request.flag("confirm"):
            write_line(f"{TAG_ERROR} " + tr("this deletes {path}; add --confirm", path=vault))
            return int(ExitCode.USAGE_ERROR)
        with editing(chassis.paths):
            vault.unlink(missing_ok=True)
        keystore.forget()
        write_line(f"{TAG_OK} " + tr("vault deleted; set the secrets again with 'kdx config set'"))
        return 0

    return _run(request, act)
