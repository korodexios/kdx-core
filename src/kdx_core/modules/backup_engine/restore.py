"""'kdx backup key' and 'kdx backup restore': the way back from a backup copy.

A copy made at ``strict`` holds ``<file>.age`` files (security/age.py); a restore decrypts
them with the identity on this machine, a key file (--key) or the recovery phrase
(--phrase). A plain copy is copied back as it is. The target must be empty or missing, so a
restore never overwrites a live project by accident.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from ...cli.render import tr, write_line
from ...constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...exceptions import KdxError
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ...owner_only import private_dir
from ...security.backup_key import restore_secret, show_key
from .marker import INCOMPLETE_MARKER, is_incomplete


class RestoreError(KdxError):
    """The copy cannot be restored as asked."""


def encryption_commands(module_name: str) -> tuple[CliCommand, ...]:
    """Return the 'key' and 'restore' subcommands of 'kdx backup'."""
    return (
        CliCommand(
            name="key",
            help="Show the backup key file and its recovery phrase (write it down).",
            module_name=module_name,
            handler=_key_command,
            remote=False,
        ),
        CliCommand(
            name="restore",
            help="Restore a backup copy into an empty folder, decrypting it when it was encrypted.",
            module_name=module_name,
            handler=_restore_command,
            remote=False,
            args=(
                CliArgument(("copy",), metavar="COPY", help="The backup copy folder."),
                CliArgument(("target",), metavar="TARGET", help="An empty folder."),
                CliArgument(
                    ("--key",),
                    dest="key_file",
                    metavar="FILE",
                    help="The identity file (AGE-SECRET-KEY-1...).",
                ),
                CliArgument(
                    ("--phrase",),
                    dest="phrase",
                    metavar="PHRASE",
                    help="The recovery phrase 'kdx backup key' showed.",
                ),
            ),
        ),
    )


def restore_tree(copy: Path, target: Path, secret: bytes | None) -> int:
    """Restore *copy* into *target*; return the number of files written."""
    from ...security.age import SUFFIX, decrypt_file

    if not copy.is_dir():
        raise RestoreError(f"{copy} is not a backup copy folder")
    if is_incomplete(copy):
        raise RestoreError(
            f"{copy} did not finish ({INCOMPLETE_MARKER})", hint="restore an older copy"
        )
    if target.exists() and any(target.iterdir()):
        raise RestoreError(f"{target} is not empty", hint="name a new or empty folder")
    written = 0
    for path in sorted(copy.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(copy)
        folder = private_dir(target / relative.parent)
        if path.name.endswith(SUFFIX):
            if secret is None:
                raise RestoreError(
                    "this copy is encrypted",
                    hint='pass --key FILE or --phrase "..." (kdx backup key)',
                )
            decrypt_file(path, folder / path.name[: -len(SUFFIX)], secret)
        else:
            shutil.copy2(path, folder / path.name)
        written += 1
    return written


def _root(request: CliRequest) -> Path:
    return Path(request.context.paths.root)


def _key_command(request: CliRequest) -> int:
    shown = show_key(_root(request))
    if shown is None:
        write_line(
            f"{TAG_NOTE} " + tr("no backup key yet: the first backup at level strict makes it")
        )
        return int(ExitCode.SUCCESS)
    write_line(f"{TAG_OK} key file  {shown['identity']}")
    write_line(f"{TAG_OK} recipient {shown['recipient']}")
    write_line(f"{TAG_OK} recovery phrase {shown['phrase']}")
    write_line(
        f"{TAG_NOTE} "
        + tr("write the phrase down away from this machine; it restores every encrypted backup")
    )
    return int(ExitCode.SUCCESS)


def _restore_command(request: CliRequest) -> int:
    try:
        secret = restore_secret(
            _root(request),
            str(request.option("key_file") or ""),
            str(request.option("phrase") or ""),
        )
        count = restore_tree(
            Path(str(request.option("copy"))), Path(str(request.option("target"))), secret
        )
    except KdxError as exc:
        write_line(f"{TAG_ERROR} {exc.message}")
        if exc.hint:
            write_line(f"{TAG_NOTE} {exc.hint}")
        return int(ExitCode.ERROR)
    write_line(
        f"{TAG_OK} "
        + tr("{count} file(s) restored into {target}", count=count, target=request.option("target"))
    )
    return int(ExitCode.SUCCESS)
