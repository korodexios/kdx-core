"""Which names a new project may have: its package must be importable next to what it needs."""

from __future__ import annotations

import keyword
import re
import sys
from collections.abc import Iterable

from ..said import said
from ..validate import ValidationResult
from .scaffold import MAX_NAME

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
RAW_NAME_PATTERN = re.compile(r"^[A-Za-z](?:[A-Za-z0-9_-]*[A-Za-z0-9])?$")
RESERVED_NAMES = frozenset(
    {"build", "dist", "docs", "kdx", "kdx_core", "kdx_ext", "src", "test", "tests", "tools"}
    | {*keyword.kwlist, *keyword.softkwlist, *sys.stdlib_module_names}  # never importable
    | {"ast_serialize", "cffi", "colorama", "coverage", "cryptography", "hatchling", "iniconfig"}
    | {"librt", "markdown_it", "markdown_it_py", "mdurl", "mypy", "mypy_extensions", "packaging"}
    | {"pathspec", "pluggy", "pycparser", "pygments", "pytest", "pytest_cov", "pyyaml", "rich"}
    | {"ruff", "tomli", "tomlkit", "trove_classifiers", "types_pyyaml", "typing_extensions"}
    | {"yaml"}  # with the two lines above: what a project installs, tests/test_command_truth.py
)


def one_of(choices: Iterable[str]) -> str:
    """Return the hint that names what an option takes."""
    return said("choose one of: {choices}", choices=", ".join(choices))


def one_tier(tiers: Iterable[str]) -> str:
    """Return the hint for --ui: the tiers, and where they are explained."""
    return said(
        "choose one of: {choices}; 'kdx ui guide' explains when to pick each",
        choices=", ".join(tiers),
    )


def validate_project_name(text: str) -> ValidationResult:
    """Accept names that can become a Python package; return the package name."""
    raw = str(text).strip()
    if not raw:
        return ValidationResult.rejected("a project name", said("a project name is required"))
    if not RAW_NAME_PATTERN.match(raw):
        return ValidationResult.rejected(
            "letters, digits, '-' or '_', starting with a letter",
            said("{name} is not a usable project name", name=repr(raw)),
        )
    if len(raw) > MAX_NAME:
        return ValidationResult.rejected(
            f"at most {MAX_NAME} characters",
            said("a project name has at most {count} characters", count=MAX_NAME),
        )
    package = raw.lower().replace("-", "_")
    if package in RESERVED_NAMES:
        return ValidationResult.rejected(
            "a name nothing else uses",
            said("{name} collides with the chassis, Python or a package it needs", name=repr(raw)),
        )
    if not NAME_PATTERN.match(package):
        return ValidationResult.rejected(
            "lower_case package name", said("{name} is not a usable project name", name=repr(raw))
        )
    return ValidationResult.accepted(package, "lower_case package name")


__all__ = [
    "NAME_PATTERN",
    "RAW_NAME_PATTERN",
    "RESERVED_NAMES",
    "one_of",
    "one_tier",
    "validate_project_name",
]
