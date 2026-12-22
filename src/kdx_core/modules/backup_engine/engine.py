"""Backup planning and execution: source tree to timestamped destination folder."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...kernel.i18n import N_
from ...units import format_bytes
from .marker import mark_finished, mark_started
from .planning import (
    STAMP_FORMAT,
    BackupError,
    BackupPlan,
    BackupSettings,
    build_plan,
    claim_target,
    default_stamp,
    parse_stamp,
)
from .sealed_copy import store_file

__all__ = [
    "STAMP_FORMAT",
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

EXCLUDE_HINT = N_(
    "give the account the right to read it, or leave it out: 'kdx backup run --exclude PATTERN' "
    "or modules.backup_engine.exclude; until then no finished copy is removed"
)
PROGRESS_SECONDS = 2.0
"""How often a long copy reports progress; a short one stays silent."""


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
    vanished: int = 0
    """Files deleted between the plan and the copy: nothing to back up, so no error."""

    def note_failure(self, source: Path, relative: Path, exc: OSError) -> None:
        """Count a file that was not copied; one deleted since the plan is no error."""
        if isinstance(exc, FileNotFoundError) and not source.exists():
            self.vanished += 1
        else:
            self.errors.append(f"{relative}: {exc.strerror or exc}")

    @property
    def complete(self) -> bool:
        """Return True when every planned file is in the copy."""
        return not self.cancelled and not self.errors

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly summary of the run."""
        return {
            "target": str(self.plan.target),
            "dry_run": self.dry_run,
            "cancelled": self.cancelled,
            "copied": self.copied,
            "bytes_copied": self.bytes_copied,
            "elapsed_seconds": round(self.elapsed, 3),
            "vanished": self.vanished,
            "errors": list(self.errors),
        }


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
    result = BackupResult(plan=plan, dry_run=simulate, errors=list(plan.unreadable))
    started = reported = time.perf_counter()
    total = len(plan.files)
    source = Path(plan.settings.source)
    if not simulate:
        # Planning only looked: another run may have taken the folder; creating it decides.
        plan.target = claim_target(plan.target)
        mark_started(plan.target, plan.files, sealed=bool(plan.settings.recipient))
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
                recipient, scratch = plan.settings.recipient, plan.settings.scratch
                destination = store_file(candidate, destination, recipient, scratch)
            result.bytes_copied += (candidate if simulate else destination).stat().st_size
            result.copied += 1
        except OSError as exc:
            result.note_failure(candidate, relative, exc)
    result.elapsed = time.perf_counter() - started
    if not simulate:
        planned = total - result.vanished
        mark_finished(plan.target, planned, result.copied, result.cancelled, len(result.errors))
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


def shortfall(result: BackupResult) -> str:
    """Return how much of the plan the copy lacks, and the first thing that failed."""
    return f"{len(result.errors)} item(s) failed, first {result.errors[0]}"


def _human(value: int) -> str:
    return format_bytes(value)
