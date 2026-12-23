"""The counted sentences of an export, each with its one and its many."""

from __future__ import annotations

from ...cli.render import ntr


def written(count: int, folder: object) -> str:
    """Say how many changes an export wrote."""
    return ntr(
        "{count} change written to {path}", "{count} changes written to {path}", count, path=folder
    )


def unchanged(count: int) -> str:
    """Say how many files stay as they are."""
    return ntr("{count} file unchanged", "{count} files unchanged", count)
