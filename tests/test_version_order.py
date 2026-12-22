"""Versions order as people read them: a prerelease sorts below its release."""

from __future__ import annotations

import pytest

from kdx_core.version import parse_version


def test_a_prerelease_sorts_below_its_release() -> None:
    rc, final, next_patch = (
        parse_version("0.7.2rc1"),
        parse_version("0.7.2"),
        parse_version("0.7.3"),
    )
    assert rc < final < next_patch
    assert rc <= final and final <= final
    assert next_patch > final > rc
    assert final >= final and next_patch >= rc


def test_partial_versions_are_padded() -> None:
    assert parse_version("1") == parse_version("1.0.0")
    assert parse_version(" 0.1 ") == parse_version("0.1.0")


def test_a_malformed_version_is_refused() -> None:
    with pytest.raises(ValueError, match="malformed"):
        parse_version("one.two")


@pytest.mark.parametrize("op", ["__lt__", "__le__", "__gt__", "__ge__"])
def test_comparing_with_a_non_version_is_not_implemented(op: str) -> None:
    assert getattr(parse_version("1.0.0"), op)((1, 0, 0)) is NotImplemented
