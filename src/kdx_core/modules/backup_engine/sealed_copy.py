"""One file into a backup copy: copied as it is, or encrypted to an age recipient (strict)."""

from __future__ import annotations

import shutil
from pathlib import Path

from .sqlite_copy import copy_database, is_database, steady


def store_file(
    candidate: Path, destination: Path, recipient: str, scratch: Path | None = None
) -> Path:
    """Copy *candidate* to *destination*, or encrypt it to *recipient* as <name>.age.

    Either way the copy keeps the mode and the time of the file, and a SQLite database is
    copied as one moment (sqlite_copy.py). Returns the path written, so the caller counts the
    bytes that really landed. *scratch* takes the snapshot of a database in a read-only folder.
    """
    if not recipient:
        if is_database(candidate):
            copy_database(candidate, destination)
        else:
            shutil.copy2(str(candidate), str(destination))
        return destination
    from ...security.age import SUFFIX, encrypt_file

    sealed = destination.with_name(destination.name + SUFFIX)
    with steady(candidate, scratch) as source:
        encrypt_file(source, sealed, recipient)
    shutil.copystat(candidate, sealed)
    return sealed
