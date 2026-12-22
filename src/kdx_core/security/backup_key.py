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

from ..owner_only import private_dir, private_file
from .keystore import key_dir, project_key_name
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
    public, identity, _ = key_files(root)
    if public.is_file():
        return public.read_text(encoding="utf-8").strip()
    from .age import identity_text, new_identity, recipient_text

    secret = new_identity()
    private_dir(public.parent)
    private_file(identity).write_text(
        f"# kdx backup identity for {project_key_name(root)}; 'kdx backup key' shows the "
        f"recovery phrase\n{identity_text(secret)}\n",
        encoding="utf-8",
    )
    private_file(public).write_text(recipient_text(secret) + "\n", encoding="utf-8")
    return recipient_text(secret)


def show_key(root: str | os.PathLike[str]) -> dict[str, str] | None:
    """Return the identity file, recipient and recovery phrase; note that it was shown."""
    public, identity, shown = key_files(root)
    if not identity.is_file():
        return None
    from .age import phrase_of, read_identity

    secret = read_identity(identity.read_text(encoding="utf-8"))
    private_file(shown)
    return {
        "identity": str(identity),
        "recipient": public.read_text(encoding="utf-8").strip(),
        "phrase": phrase_of(secret),
    }


def restore_secret(
    root: str | os.PathLike[str], key_file: str = "", phrase: str = ""
) -> bytes | None:
    """Return the identity a restore uses: --phrase, --key, else this machine's own, else None."""
    from .age import read_identity, secret_from_phrase

    if phrase:
        return secret_from_phrase(phrase)
    path = Path(key_file) if key_file else key_files(root)[1]
    if not path.is_file():
        return None
    return read_identity(path.read_text(encoding="utf-8"))


def phrase_unseen(config: Any, root: str | os.PathLike[str]) -> bool:
    """Return True at a backup-encrypting level whose recovery phrase was never shown."""
    _, identity, shown = key_files(root)
    return policy_for(config).seal_backups and identity.is_file() and not shown.exists()
