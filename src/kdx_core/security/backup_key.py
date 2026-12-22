"""The age key pair that encrypts backups at ``strict``: made on first need, kept off the project.

``~/.config/kdx/<name>.backup.pub`` (the recipient) is all a backup run needs. The identity
``<name>.backup.key`` sits beside it, owner-only, so a restore on the same machine needs no
argument; its 32 bytes are also the recovery phrase 'kdx backup key' shows, which restores
the backups of a machine that is gone. Until the phrase was shown once, 'kdx doctor' asks
for it to be written down.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from ..exceptions import KdxError
from ..fsio import atomic_write_text
from ..owner_only import private_file
from .keystore import creating, key_dir, project_key_name
from .level import policy_for


def key_files(root: str | os.PathLike[str]) -> tuple[Path, Path, Path]:
    """Return the recipient, identity and 'phrase shown' files of the project at *root*."""
    base = f"{project_key_name(root)}.backup"  # never <name>.key: that is the master key file
    folder = key_dir()
    return folder / f"{base}.pub", folder / f"{base}.key", folder / f"{base}.shown"


def backup_recipient(config: Any, root: str | os.PathLike[str]) -> str:
    """Return the age recipient backups are encrypted to, or '' when the level copies plainly."""
    if not policy_for(config).seal_backups:
        return ""
    found = _recipient(root)
    if found:
        return found
    name = project_key_name(root)
    with creating(f"{name}-backup"):
        return _recipient(root) or _write_pair(root, name)  # another run may have been faster


def _recipient(root: str | os.PathLike[str]) -> str:
    """Return the recipient on file; '' when there is none or it is not the one of the key here.

    A pair that does not belong together makes copies this machine cannot open. Without the
    identity (kept elsewhere on purpose) or with one that does not read, the file is all there is.
    """
    from .age import read_identity, recipient_text

    public, identity, _ = key_files(root)
    if not public.is_file():
        return ""
    noted = public.read_text(encoding="utf-8").strip()
    try:
        mine = recipient_text(read_identity(identity.read_text(encoding="utf-8")))
    except (OSError, ValueError, KdxError):
        return noted
    return noted if noted == mine else ""


def _write_pair(root: str | os.PathLike[str], name: str) -> str:
    """Make the identity unless there is one, then the recipient that belongs to it."""
    from .age import identity_text, new_identity, read_identity, recipient_text

    public, identity, shown = key_files(root)
    if identity.is_file():  # brought here without its .pub: it still opens the old copies
        secret = read_identity(identity.read_text(encoding="utf-8"))
    else:
        secret = new_identity()
        shown.unlink(missing_ok=True)  # a new phrase, which nobody has seen
        note = f"# kdx backup identity for {name}; 'kdx backup key' shows the recovery phrase"
        atomic_write_text(identity, f"{note}\n{identity_text(secret)}\n", private=True)
    atomic_write_text(public, recipient_text(secret) + "\n", private=True)
    return recipient_text(secret)


def show_key(root: str | os.PathLike[str]) -> dict[str, str] | None:
    """Return the identity file, recipient and recovery phrase; note that it was shown."""
    _, identity, shown = key_files(root)
    if not identity.is_file():
        return None
    from .age import phrase_of, read_identity, recipient_text

    secret = read_identity(identity.read_text(encoding="utf-8"))
    private_file(shown)
    return {
        "identity": str(identity),
        "recipient": recipient_text(secret),
        "phrase": phrase_of(secret),
    }


def restore_secret(
    root: str | os.PathLike[str], key_file: str = "", phrase: str = ""
) -> bytes | None:
    """Return the identity a restore uses: --phrase, --key, else this machine's own, else None."""
    from .age import read_identity, secret_from_phrase

    if phrase:
        return secret_from_phrase(phrase)
    path = Path(key_file).expanduser() if key_file else key_files(root)[1]
    if not key_file and not path.is_file():
        return None
    try:
        return read_identity(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise KdxError(f"{path} is no key file that can be read: {exc}") from exc


def phrase_unseen(config: Any, root: str | os.PathLike[str]) -> bool:
    """Return True at a backup-encrypting level whose recovery phrase was never shown."""
    _, identity, shown = key_files(root)
    return policy_for(config).seal_backups and identity.is_file() and not shown.exists()
