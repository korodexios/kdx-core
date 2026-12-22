"""One file of a transaction: its hash, its mode or link, and putting it back as it was."""

from __future__ import annotations

import contextlib
import hashlib
import os
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..fsio import atomic_write_bytes


@dataclass(frozen=True, slots=True)
class RecoveryOutcome:
    """What :meth:`TransactionManager.recover` did with one unfinished transaction."""

    txn_id: str
    action: str
    detail: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"id": self.txn_id, "action": self.action, "detail": self.detail}


def sha256_bytes(data: bytes) -> str:
    """Return the hex SHA-256 of *data*."""
    return hashlib.sha256(data).hexdigest()


def file_hash(path: Path) -> str | None:
    try:
        return sha256_bytes(path.read_bytes())
    except FileNotFoundError:
        return None
    except IsADirectoryError:
        return None


def shape_of(target: Path) -> dict[str, Any]:
    """Return the mode of *target* and, for a symbolic link, where it points."""
    try:
        return {
            "mode": stat.S_IMODE(target.stat().st_mode),
            "link": os.readlink(target) if target.is_symlink() else None,
        }
    except OSError:
        return {"mode": None, "link": None}


def put_back(target: Path, data: bytes, op: Mapping[str, Any]) -> None:
    """Restore one file as it was: a link as a link, a file with the mode it had."""
    if op.get("link"):
        with contextlib.suppress(FileNotFoundError):
            target.unlink()
        target.symlink_to(str(op["link"]))
        return
    mode = op.get("mode")
    atomic_write_bytes(target, data, private=mode is not None and not mode & 0o077)
    if mode is not None:
        os.chmod(target, mode)
