"""The counted sentences of 'kdx locale', each with its one and its many."""

from __future__ import annotations

from .render import ntr


def need_attention(count: int) -> str:
    """Say how many catalogues are not complete."""
    return ntr("{count} catalogue needs attention", "{count} catalogues need attention", count)


def obsolete_removed(count: int) -> str:
    """Say how many obsolete translations were pruned."""
    return ntr(
        "{count} obsolete translation removed", "{count} obsolete translations removed", count
    )


def strings_left(count: int, locale: str) -> str:
    """Say how many strings wait for a translation."""
    return ntr(
        "{count} string left for {locale}",
        "{count} strings left for {locale}",
        count,
        locale=locale,
    )


def accepted(count: int, locale: str) -> str:
    """Say how many translations were taken over."""
    return ntr(
        "{count} translation accepted for {locale}",
        "{count} translations accepted for {locale}",
        count,
        locale=locale,
    )
