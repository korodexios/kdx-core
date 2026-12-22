"""One file into a backup copy: copied as it is, or encrypted to an age recipient (strict)."""

from __future__ import annotations

import shutil
from pathlib import Path


def store_file(candidate: Path, destination: Path, recipient: str) -> Path:
    """Copy *candidate* to *destination*, or encrypt it to *recipient* as <name>.age.

    Returns the path written, so the caller counts the bytes that really landed.
    """
    if not recipient:
        shutil.copy2(str(candidate), str(destination))
        return destination
    from ...security.age import SUFFIX, encrypt_file

    sealed = destination.with_name(destination.name + SUFFIX)
    encrypt_file(candidate, sealed, recipient)
    return sealed
