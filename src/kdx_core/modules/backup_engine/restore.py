"""'kdx backup key' and 'kdx backup restore': the way back from a backup copy.

A copy made at ``strict`` holds ``<file>.age`` files (security/age.py); a restore decrypts
them with the identity on this machine, a key file (--key) or the recovery phrase
(--phrase). A plain copy is copied back as it is. The target must be empty or missing, so a
restore never overwrites a live project by accident.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from ...cli.render import ntr, tr, write_error, write_line
from ...cli.typed_value import typed_value
from ...constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...exceptions import KdxError
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ...owner_only import private_dir
from ...said import said
from ...security.backup_key import restore_secret, show_key
from .marker import INCOMPLETE_MARKER, MARKERS, PLAIN_MARKER, SEALED_MARKER, is_incomplete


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
                    help="The recovery phrase 'kdx backup key' showed; '-' asks for it, or "
                    "reads it from a pipe, so it stays out of the process list.",
                ),
            ),
        ),
    )


def _refuse(copy: Path, target: Path) -> None:
    """Say why *copy* cannot be restored into *target* before anything is written."""
    if not copy.is_dir():
        raise RestoreError(said("{path} is not a backup copy folder", path=copy))
    if is_incomplete(copy):
        raise RestoreError(
            said("{path} did not finish ({marker})", path=copy, marker=INCOMPLETE_MARKER),
            hint=said("restore an older copy"),
        )
    if target.exists() and not target.is_dir():
        raise RestoreError(
            said("{path} is not a folder", path=target), hint=said("name a new or empty folder")
        )
    if target.exists() and any(target.iterdir()):
        raise RestoreError(
            said("{path} is not empty", path=target), hint=said("name a new or empty folder")
        )
    if target.resolve().is_relative_to(copy.resolve()):
        raise RestoreError(
            said("{path} is inside the copy", path=target), hint=said("name a folder outside it")
        )


def restore_tree(copy: Path, target: Path, secret: bytes | None) -> int:
    """Restore *copy* into *target*; return the number of files written."""
    from ...security.age import SUFFIX, decrypt_file

    _refuse(copy, target)
    files = [
        path
        for path in sorted(copy.rglob("*"))
        if path.is_file()
        and not path.is_symlink()
        and path.relative_to(copy).as_posix() not in MARKERS
    ]
    encrypted = _encrypted(copy, files)
    if encrypted and secret is None:
        raise RestoreError(
            said("this copy is encrypted"),
            hint=said('pass --key FILE or --phrase "..." (kdx backup key)'),
        )
    for path in files:
        folder = private_dir(target / path.relative_to(copy).parent)
        if secret is not None and encrypted and path.name.endswith(SUFFIX):
            written = folder / path.name[: -len(SUFFIX)]
            decrypt_file(path, written, secret)
            shutil.copystat(path, written)
        else:
            shutil.copy2(path, folder / path.name)
    return len(files)


def _encrypted(copy: Path, files: list[Path]) -> bool:
    """Return True when the backup encrypted this copy; False leaves the project's .age files be.

    A copy says so itself (marker.py). One made before 0.18 does not: there every file of an
    encrypted copy ends in .age, while a plain copy that holds nothing else is not a project.
    """
    from ...security.age import SUFFIX

    if (copy / SEALED_MARKER).is_file():
        return True
    if (copy / PLAIN_MARKER).is_file():
        return False
    return bool(files) and all(path.name.endswith(SUFFIX) for path in files)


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
    phrase = str(request.option("phrase") or "")
    try:
        secret = restore_secret(
            _root(request),
            str(request.option("key_file") or ""),
            typed_value(request, "--phrase", None, ask=True) if phrase == "-" else phrase,
        )
        count = restore_tree(
            Path(str(request.option("copy"))), Path(str(request.option("target"))), secret
        )
    except KdxError as exc:
        write_error(exc)
        return int(ExitCode.ERROR)
    except (OSError, ValueError) as exc:
        write_line(f"{TAG_ERROR} {exc}")
        return int(ExitCode.ERROR)
    write_line(
        f"{TAG_OK} "
        + ntr(
            "{count} file restored into {target}",
            "{count} files restored into {target}",
            count,
            target=request.option("target"),
        )
    )
    if left := sum(1 for _ in Path(str(request.option("target"))).rglob("*.age")):
        write_line(
            f"{TAG_NOTE} "
            + ntr(
                "{count} .age file was restored as it is",
                "{count} .age files were restored as they are",
                left,
            )
        )
    return int(ExitCode.SUCCESS)
