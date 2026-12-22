"""What a backup copies and where to: the walk over the source tree and the target folder."""

from __future__ import annotations

import fnmatch
import os
import stat
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .sqlite_copy import SNAPSHOT_PREFIX, database_of

STAMP_FORMAT = "%Y-%m-%dT%H-%M-%S"


class BackupError(ValueError):
    """A polite backup failure: a message, a hint, and no traceback."""

    def __init__(self, message: str, *, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        return self.message if not self.hint else f"{self.message} (hint: {self.hint})"


class OverBudget(BackupError):
    """The plan is larger than the limit: the one refusal --force may overrule."""


@dataclass(frozen=True, slots=True)
class BackupSettings:
    """Everything needed to plan a backup, resolved from config plus CLI flags."""

    source: Path
    dest: Path
    include: tuple[str, ...] = ("*",)
    exclude: tuple[str, ...] = ()
    max_bytes: int | None = None
    dry_run: bool = False
    follow_symlinks: bool = False
    stamp: str = ""
    recipient: str = ""  # an age1... key: every file is stored encrypted as <name>.age
    withheld: tuple[Path, ...] = ()  # files no copy may hold, under whatever name a link gives them
    scratch: Path | None = None  # an owner-only place for a snapshot when the source is read-only

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly view with absolute paths."""
        return {
            "source": str(self.source),
            "dest": str(self.dest),
            "include": list(self.include),
            "exclude": list(self.exclude),
            "max_bytes": self.max_bytes,
            "dry_run": self.dry_run,
            "follow_symlinks": self.follow_symlinks,
            "stamp": self.stamp or default_stamp(),
        }


@dataclass(slots=True)
class BackupPlan:
    """What a backup would do: files, bytes, target folder, and skipped entries."""

    settings: BackupSettings
    target: Path
    files: list[Path] = field(default_factory=list)
    total_bytes: int = 0
    skipped: list[str] = field(default_factory=list)
    auto_excluded: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    """What the account may not read: it belongs in the copy, so a run reports it as an error."""

    @property
    def file_count(self) -> int:
        """Return how many files the plan covers."""
        return len(self.files)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly summary of the plan."""
        return {
            "target": str(self.target),
            "files": self.file_count,
            "total_bytes": self.total_bytes,
            "skipped": len(self.skipped),
            "auto_excluded": list(self.auto_excluded),
            "unreadable": list(self.unreadable),
            "sample": [str(path.relative_to(self.settings.source)) for path in self.files[:10]],
        }


def default_stamp(now: float | None = None) -> str:
    """Return a filesystem-safe timestamp for the destination folder."""
    return datetime.fromtimestamp(now if now is not None else time.time()).strftime(STAMP_FORMAT)


def parse_stamp(label: str) -> float | None:
    """Return the moment a backup folder name stands for, or None when it is no stamp.

    '_unique_target' names a second copy of the same second '<stamp>-1', '<stamp>-2', ...;
    that suffix is part of the stamp too, or retention would never see those copies.
    """
    text = str(label)
    head, separator, tail = text.rpartition("-")
    candidates = [text]
    if separator and tail.isdigit() and tail == str(int(tail)) and int(tail) > 0:
        candidates.append(head)
    for candidate in candidates:
        try:
            return datetime.strptime(candidate, STAMP_FORMAT).timestamp()
        except ValueError:
            continue
    return None


def _unique_target(dest: Path, label: str) -> Path:
    """Return a destination folder under *dest* that no earlier backup has taken.

    ``STAMP_FORMAT`` carries one second of resolution, so two runs inside the same
    second - rapid CLI invocations, a sub-second schedule interval, a fast test -
    would otherwise plan the identical folder and clobber it. When ``dest / label``
    already exists, an incrementing suffix (``-1``, ``-2``, ...) is appended until a
    free name is found, so every planned backup owns a distinct, isolated directory.
    """
    candidate = dest / label
    if not candidate.exists():
        return candidate
    index = 1
    while True:
        candidate = dest / f"{label}-{index}"
        if not candidate.exists():
            return candidate
        index += 1


def claim_target(target: Path) -> Path:
    """Create *target*, or the next free '<stamp>-N' beside it, and return what was made.

    'mkdir(exist_ok=False)' is atomic, so two runs that planned the same folder never
    write into one: the second gets a suffix, and retention still reads it as a stamp.
    """
    parent, label = target.parent, target.name
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError(
            f"backup destination {parent} cannot be made: {exc}", hint="Point --dest at a folder."
        ) from exc
    head, separator, tail = label.rpartition("-")
    base = head if separator and tail.isdigit() and parse_stamp(head) is not None else label
    candidate, index = target, 0
    while True:
        try:
            candidate.mkdir(mode=0o700, exist_ok=False)  # a copy holds secrets: owner only
        except FileExistsError:
            index += 1
            candidate = parent / f"{base}-{index}"
            continue
        return candidate


def build_plan(settings: BackupSettings, *, stamp: str | None = None) -> BackupPlan:
    """Walk the source tree and decide what a backup would copy."""
    source = Path(settings.source)
    if not source.exists():
        raise BackupError(
            f"backup source {source} does not exist",
            hint="Point --source (or modules.backup_engine.source) at a real directory.",
        )
    if not source.is_dir():
        raise BackupError(f"backup source {source} is not a directory", hint="Backups copy trees.")
    dest = Path(settings.dest)
    _refuse_same_folder(source, dest)
    target = _unique_target(dest, stamp or settings.stamp or default_stamp())
    plan = BackupPlan(settings=settings, target=target)
    # The destination guard is a path, not a pattern: matched against every segment it
    # would also drop an unrelated folder that merely shares the destination's name.
    guard = _destination_guard(source, dest)
    if guard is not None:
        plan.auto_excluded.append(guard)
    withheld = {Path(item).resolve() for item in settings.withheld}

    def unreadable(exc: OSError) -> None:
        plan.unreadable.append(
            f"{_relative(source, Path(exc.filename))}: {exc.strerror or 'cannot be read'}"
        )

    source_stat = source.stat()
    visited = {(source_stat.st_dev, source_stat.st_ino)}
    walk = os.walk(source, onerror=unreadable, followlinks=settings.follow_symlinks)
    for root, dirs, files in walk:
        dirs[:] = _folders(plan, Path(root), dirs, guard, visited)
        for name in sorted(files):
            _consider(plan, Path(root) / name, withheld)
    if settings.max_bytes is not None and plan.total_bytes > settings.max_bytes:
        raise OverBudget(
            f"backup would copy {plan.total_bytes} bytes, over the {settings.max_bytes} byte limit",
            hint="Raise modules.backup_engine.max_size, pass --max-size, or narrow --include.",
        )
    return plan


def _folders(
    plan: BackupPlan,
    root: Path,
    names: Sequence[str],
    guard: str | None,
    visited: set[tuple[int, int]],
) -> list[str]:
    """Return the folders in *root* the walk goes into; a link cycle is noted and left."""
    source, settings = Path(plan.settings.source), plan.settings
    kept: list[str] = []
    for name in sorted(names):
        child = root / name
        relative = _relative(source, child)
        if _excluded(relative, settings.exclude) or _under(relative, guard):
            continue
        marker = _directory_marker(child) if settings.follow_symlinks else None
        if marker is not None:
            if marker in visited:
                plan.skipped.append(f"{relative} (symlink cycle)")
                continue
            visited.add(marker)
        kept.append(name)
    return kept


def _consider(plan: BackupPlan, candidate: Path, withheld: set[Path]) -> None:
    """Add one file to *plan*, or say in its 'skipped' or 'unreadable' list why not."""
    settings = plan.settings
    relative = _relative(Path(settings.source), candidate)
    if _excluded(relative, settings.exclude) or not _included(relative, settings.include):
        plan.skipped.append(relative)
        return
    if candidate.is_symlink() and not settings.follow_symlinks:
        plan.skipped.append(f"{relative} (symlink)")
        return
    if withheld and settings.follow_symlinks and candidate.resolve() in withheld:
        plan.skipped.append(f"{relative} (never copied)")
        return
    try:
        status = candidate.stat()
        if not stat.S_ISREG(status.st_mode):  # reading a pipe or a device may never end
            plan.skipped.append(f"{relative} (not a regular file)")
            return
        part_of = database_of(candidate)
    except FileNotFoundError:
        plan.skipped.append(f"{relative} (gone)")
        return
    except OSError as exc:
        plan.unreadable.append(f"{relative}: {exc.strerror or 'cannot be read'}")
        return
    if candidate.name.startswith(SNAPSHOT_PREFIX) or part_of:
        plan.skipped.append(f"{relative} (inside the copy of {part_of or 'its database'})")
        return
    plan.files.append(candidate)
    plan.total_bytes += status.st_size


def _destination_guard(source: Path, dest: Path) -> str | None:
    """Return the source-relative destination path when the destination sits inside the source.

    Backing up "." into "./var/lib/backups" would otherwise walk into the very
    folder the engine is writing to, so the planner prunes that subtree itself.
    """
    try:
        source_root = source.resolve()
        dest_root = dest.resolve()
    except OSError:
        return None
    if source_root == dest_root or source_root not in dest_root.parents:
        return None
    return dest_root.relative_to(source_root).as_posix()


def _refuse_same_folder(source: Path, dest: Path) -> None:
    try:
        same = os.path.samefile(source, dest)
    except OSError:
        same = source.resolve() == dest.resolve()
    if same:
        raise BackupError(
            f"backup destination {dest} is the source directory itself",
            hint="point --source and --dest (or the matching config keys) at different folders",
        )


def _directory_marker(child: Path) -> tuple[int, int] | None:
    """Return an identity for a symlinked directory so cycles can be pruned."""
    if not child.is_symlink():
        return None
    try:
        info = child.stat()
    except OSError:
        return None
    return (info.st_dev, info.st_ino)


def _relative(source: Path, candidate: Path) -> str:
    try:
        return candidate.relative_to(source).as_posix()
    except ValueError:
        return candidate.as_posix()


def _under(relative: str, prefix: str | None) -> bool:
    """Return True when *relative* is *prefix* itself or lies below it."""
    if not prefix:
        return False
    return relative == prefix or relative.startswith(prefix + "/")


def _excluded(relative: str, patterns: Sequence[str]) -> bool:
    parts = relative.split("/")
    for pattern in patterns:
        cleaned = pattern.strip()
        if not cleaned:
            continue
        if any(fnmatch.fnmatch(part, cleaned) for part in parts):
            return True
        if fnmatch.fnmatch(relative, cleaned) or fnmatch.fnmatch(relative, f"{cleaned}/*"):
            return True
    return False


def _included(relative: str, patterns: Sequence[str]) -> bool:
    cleaned = [pattern.strip() for pattern in patterns if pattern.strip()]
    if not cleaned or cleaned == ["*"]:
        return True
    name = Path(relative).name
    for pattern in cleaned:
        if fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(name, pattern):
            return True
    return False
