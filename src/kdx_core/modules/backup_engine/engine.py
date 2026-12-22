"""Backup planning and execution: source tree to timestamped destination folder."""

from __future__ import annotations

import fnmatch
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ...units import format_bytes
from .marker import mark_finished, mark_started
from .sealed_copy import store_file

__all__ = [
    "BackupError",
    "BackupPlan",
    "BackupResult",
    "BackupSettings",
    "build_plan",
    "default_stamp",
    "describe_plan",
    "describe_result",
    "execute_plan",
    "parse_stamp",
]

STAMP_FORMAT = "%Y-%m-%dT%H-%M-%S"
PROGRESS_SECONDS = 2.0
"""How often a long copy reports progress; a short one stays silent."""


class BackupError(ValueError):
    """A polite backup failure: a message, a hint, and no traceback."""

    def __init__(self, message: str, *, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        return self.message if not self.hint else f"{self.message} (hint: {self.hint})"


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
            "sample": [str(path.relative_to(self.settings.source)) for path in self.files[:10]],
        }


@dataclass(slots=True)
class BackupResult:
    """Outcome of running (or simulating) a plan."""

    plan: BackupPlan
    copied: int = 0
    bytes_copied: int = 0
    elapsed: float = 0.0
    dry_run: bool = False
    errors: list[str] = field(default_factory=list)
    cancelled: bool = False

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly summary of the run."""
        return {
            "target": str(self.plan.target),
            "dry_run": self.dry_run,
            "cancelled": self.cancelled,
            "copied": self.copied,
            "bytes_copied": self.bytes_copied,
            "elapsed_seconds": round(self.elapsed, 3),
            "errors": list(self.errors),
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


def _claim_target(target: Path) -> Path:
    """Create *target*, or the next free '<stamp>-N' beside it, and return what was made.

    'mkdir(exist_ok=False)' is atomic, so two runs that planned the same folder never
    write into one: the second gets a suffix, and retention still reads it as a stamp.
    """
    parent, label = target.parent, target.name
    parent.mkdir(parents=True, exist_ok=True)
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
    label = stamp or settings.stamp or default_stamp()
    dest = Path(settings.dest)
    _refuse_same_folder(source, dest)
    target = _unique_target(dest, label)
    plan = BackupPlan(settings=settings, target=target)
    patterns = list(settings.exclude)
    # The destination guard is a path, not a pattern: matched against every segment it
    # would also drop an unrelated folder that merely shares the destination's name.
    guard = _destination_guard(source, dest)
    if guard is not None:
        plan.auto_excluded.append(guard)
    visited: set[tuple[int, int]] = set()
    source_stat = source.stat()
    visited.add((source_stat.st_dev, source_stat.st_ino))
    for root, dirs, files in os.walk(source, followlinks=settings.follow_symlinks):
        root_path = Path(root)
        kept: list[str] = []
        for name in sorted(dirs):
            child = root_path / name
            relative = _relative(source, child)
            if _excluded(relative, patterns) or _under(relative, guard):
                continue
            marker = _directory_marker(child) if settings.follow_symlinks else None
            if marker is not None:
                if marker in visited:
                    plan.skipped.append(f"{relative} (symlink cycle)")
                    continue
                visited.add(marker)
            kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            candidate = root_path / name
            relative = _relative(source, candidate)
            if _excluded(relative, settings.exclude):
                plan.skipped.append(relative)
                continue
            if not _included(relative, settings.include):
                plan.skipped.append(relative)
                continue
            if candidate.is_symlink() and not settings.follow_symlinks:
                plan.skipped.append(f"{relative} (symlink)")
                continue
            try:
                size = candidate.stat().st_size
            except OSError as exc:
                plan.skipped.append(f"{relative} ({exc.strerror or 'stat failed'})")
                continue
            plan.files.append(candidate)
            plan.total_bytes += size
    if settings.max_bytes is not None and plan.total_bytes > settings.max_bytes:
        raise BackupError(
            f"backup would copy {plan.total_bytes} bytes, over the {settings.max_bytes} byte limit",
            hint="Raise modules.backup_engine.max_size, pass --max-size, or narrow --include.",
        )
    return plan


def execute_plan(
    plan: BackupPlan,
    *,
    dry_run: bool | None = None,
    should_stop: Callable[[], bool] | None = None,
    progress: Callable[[BackupResult, int], object] | None = None,
) -> BackupResult:
    """Copy planned files into the target folder (or simulate when dry_run).

    *should_stop* is asked before every file; once it answers True the copy ends there
    and the result says so ('cancelled'), leaving the files already copied in place.
    *progress* hears the running result at most every PROGRESS_SECONDS.
    """
    simulate = plan.settings.dry_run if dry_run is None else bool(dry_run)
    result = BackupResult(plan=plan, dry_run=simulate)
    started = time.perf_counter()
    reported = started
    total = len(plan.files)
    source = Path(plan.settings.source)
    if not simulate:
        # Planning only looked: another run (a scheduled sweep, a second terminal) may
        # have taken the same folder since. Creating it is the claim that decides.
        plan.target = _claim_target(plan.target)
        mark_started(plan.target, total)  # removed only once every file is copied
    for candidate in plan.files:
        if should_stop is not None and should_stop():
            result.cancelled = True
            break
        if progress is not None and time.perf_counter() - reported >= PROGRESS_SECONDS:
            reported = time.perf_counter()
            progress(result, total)
        relative = candidate.relative_to(source)
        destination = plan.target / relative
        try:
            if not simulate:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination = store_file(candidate, destination, plan.settings.recipient)
            result.bytes_copied += (candidate if simulate else destination).stat().st_size
            result.copied += 1
        except OSError as exc:
            result.errors.append(f"{relative}: {exc.strerror or exc}")
    result.elapsed = time.perf_counter() - started
    if not simulate:
        mark_finished(plan.target, total, result.copied, result.cancelled, len(result.errors))
    return result


def describe_plan(plan: BackupPlan) -> list[tuple[str, Any]]:
    """Return key/value rows describing a plan for the CLI."""
    return [
        ("source", str(plan.settings.source)),
        ("destination", str(plan.target)),
        ("include", ", ".join(plan.settings.include) or "-"),
        ("exclude", ", ".join(plan.settings.exclude) or "-"),
        *([("auto-excluded", ", ".join(plan.auto_excluded))] if plan.auto_excluded else []),
        ("files", plan.file_count),
        ("total size", _human(plan.total_bytes)),
        ("skipped", len(plan.skipped)),
        ("mode", "dry run" if plan.settings.dry_run else "copy"),
    ]


def describe_result(result: BackupResult) -> list[tuple[str, Any]]:
    """Return key/value rows describing a run for the CLI."""
    return [
        ("target", str(result.plan.target)),
        ("mode", "dry run" if result.dry_run else "copy"),
        (
            "files copied",
            f"{result.copied} (cancelled; the rest was not copied)"
            if result.cancelled
            else result.copied,
        ),
        ("bytes copied", _human(result.bytes_copied)),
        ("elapsed", f"{result.elapsed:.3f} s"),
        ("errors", ", ".join(result.errors) if result.errors else "none"),
    ]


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


def _human(value: int) -> str:
    return format_bytes(value)
