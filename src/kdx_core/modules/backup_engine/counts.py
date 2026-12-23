"""The counted sentences of a backup, each with its one and its many."""

from __future__ import annotations

from ...cli.render import ntr
from ...units import format_bytes
from .engine import BackupResult


def so_far(result: BackupResult, total: int) -> str:
    """Say how far a copy has come."""
    return ntr(
        "{copied}/{total} file, {size} so far",
        "{copied}/{total} files, {size} so far",
        total,
        copied=result.copied,
        total=total,
        size=format_bytes(result.bytes_copied),
    )


def cancelled(result: BackupResult) -> str:
    """Say what a cancelled copy leaves behind."""
    return ntr(
        "cancelled after {count} file; the partial copy stays at {target}",
        "cancelled after {count} files; the partial copy stays at {target}",
        result.copied,
        target=result.plan.target,
    )


def finished(result: BackupResult) -> str:
    """Say what was copied, or would be."""
    if result.dry_run:
        return ntr("{count} file would be copied", "{count} files would be copied", result.copied)
    return ntr("{count} file copied", "{count} files copied", result.copied)
