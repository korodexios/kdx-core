"""Retention: which copies stand in the destination, and which are old enough to go."""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from ...constants import TAG_NOTE
from ...units import format_bytes
from .marker import is_incomplete
from .planning import STAMP_FORMAT, parse_stamp

SECONDS_PER_DAY: Final[float] = 86_400.0


@dataclass(slots=True)
class PruneReport:
    """What one retention pass removed, how many copies it looked at, and what it freed.

    Reclaimed bytes are the sizes of the files the pass deleted, measured before the
    folder is gone: a retention sweep is space accounting an operator can check with
    'kdx doctor' against the destination it just thinned.
    """

    removed: int = 0
    scanned: int = 0
    reclaimed_bytes: int = 0


@dataclass(slots=True)
class RetentionReport:
    """The retention policy, the copies standing in the destination, and the sweep record.

    'expired_now' counts the standing copies the current window says the next sweep
    would remove; the sweep counters name this process, so a running daemon's own
    record answers through 'kdx status', 'kdx doctor', or 'kdx --remote backup
    retention', which runs the report inside the daemon.
    """

    dest: str = ""
    window_days: int = 0
    sweep_interval_seconds: float = 0.0
    sweep_scheduled: bool = False
    copies_standing: int = 0
    copies_bytes: int = 0
    expired_now: int = 0
    oldest_stamp: str = ""
    newest_stamp: str = ""
    sweeps: int = 0
    last_sweep_seconds_ago: float | None = None
    last_sweep_removed: int = 0
    removed_total: int = 0
    reclaimed_bytes: int = 0
    refusals: int = 0
    incomplete: int = 0  # copies that never finished ('.kdx-incomplete'); not in copies_standing

    def as_dict(self) -> dict[str, Any]:
        """Return the machine shape: raw bytes plus a human rendering of each total."""
        return {
            "dest": self.dest,
            "window_days": self.window_days,
            "sweep_interval_seconds": self.sweep_interval_seconds,
            "sweep_scheduled": self.sweep_scheduled,
            "copies_standing": self.copies_standing,
            "copies_bytes": self.copies_bytes,
            "copies_human": format_bytes(self.copies_bytes),
            "expired_now": self.expired_now,
            "oldest_stamp": self.oldest_stamp,
            "newest_stamp": self.newest_stamp,
            "sweeps": self.sweeps,
            "last_sweep_seconds_ago": self.last_sweep_seconds_ago,
            "last_sweep_removed": self.last_sweep_removed,
            "removed_total": self.removed_total,
            "reclaimed_bytes": self.reclaimed_bytes,
            "reclaimed_human": format_bytes(self.reclaimed_bytes),
            "refusals": self.refusals,
            "incomplete": self.incomplete,
        }


def standing_copies(dest: Path) -> list[tuple[float, Path]]:
    """Return (moment, folder) of every backup copy directly inside *dest*, oldest first.

    Only a folder whose own name is a backup stamp counts, a same-second sibling
    ('<stamp>-1') too, so what the operator put there by hand is never touched.
    """
    if not dest.is_dir():
        return []
    folders = [(parse_stamp(child.name), child) for child in sorted(dest.iterdir())]
    found = [(at, child) for at, child in folders if at is not None and child.is_dir()]
    return sorted(found, key=lambda item: item[0])


def _spared(copies: list[tuple[float, Path]]) -> set[Path]:
    """Return what stays whatever its age, the way back: the newest copy that finished.

    Where none did, an unfinished copy is all there is: the newest and the fullest stay.
    """
    finished = [folder for _, folder in copies if not is_incomplete(folder)]
    if finished or not copies:
        return set(finished[-1:])
    folders = [folder for _, folder in copies]
    return {folders[-1], max(folders, key=_tree_bytes)}


def prune_copies(
    dest: Path, days: int, *, keep: Path | None = None, short: bool = False, logger: Any
) -> PruneReport:
    """Remove the copies in *dest* older than *days*; 0 days removes nothing.

    What ``_spared`` names stays however old it is, and so does *keep* (the copy a run just
    made). *short* removes unfinished copies only: a run that failed replaces no good copy, yet
    its predecessors must not pile up. A copy that would not delete (a permissions problem, a file
    still open) is reported and stays; the sweep moves on rather than failing over one folder.
    """
    report = PruneReport()
    copies = standing_copies(dest) if days > 0 else []
    spared = _spared(copies)
    cutoff = time.time() - days * SECONDS_PER_DAY
    for stamp, folder in copies:
        if stamp >= cutoff or folder in {keep, *spared} or (short and not is_incomplete(folder)):
            continue
        report.scanned += 1
        freed = _tree_bytes(folder)
        try:
            shutil.rmtree(folder)
        except OSError as exc:
            logger.warning(f"{TAG_NOTE} backup copy stayed", copy=str(folder), reason=str(exc))
            continue
        report.removed += 1
        report.reclaimed_bytes += freed
    return report


def count_copies(report: RetentionReport, dest: Path) -> None:
    """Fill in the copies standing in *dest*: how many, how large, how old, how many expired."""
    copies = standing_copies(dest)
    finished = [(at, folder) for at, folder in copies if not is_incomplete(folder)]
    report.incomplete = len(copies) - len(finished)
    report.copies_standing = len(finished)
    report.copies_bytes = sum(_tree_bytes(folder) for _, folder in finished)
    if not finished:
        return
    if report.window_days > 0:
        cutoff = time.time() - report.window_days * SECONDS_PER_DAY
        report.expired_now = sum(1 for at, _ in finished[:-1] if at < cutoff)
    report.oldest_stamp = datetime.fromtimestamp(finished[0][0]).strftime(STAMP_FORMAT)
    report.newest_stamp = datetime.fromtimestamp(finished[-1][0]).strftime(STAMP_FORMAT)


def describe_retention(report: RetentionReport) -> list[tuple[str, Any]]:
    """Render the retention report as operator rows."""
    if report.window_days > 0:
        window = f"{report.window_days} day(s)"
    else:
        window = "off (copies age out only as copies land)"
    if report.sweep_interval_seconds > 0:
        sweep = f"every {report.sweep_interval_seconds} s"
        sweep += " (on the clock)" if report.sweep_scheduled else " (no clock yet)"
    else:
        sweep = "only as a copy lands"
    rows: list[tuple[str, Any]] = [
        ("destination", report.dest),
        ("window", window),
        ("sweep", sweep),
        ("copies standing", f"{report.copies_standing} ({format_bytes(report.copies_bytes)})"),
        ("unfinished copies", report.incomplete),
        ("oldest / newest", f"{report.oldest_stamp or '-'} / {report.newest_stamp or '-'}"),
        ("past the window now", report.expired_now),
        ("sweeps run", report.sweeps),
        (
            "last sweep",
            "never"
            if report.last_sweep_seconds_ago is None
            else f"{report.last_sweep_seconds_ago} s ago ({report.last_sweep_removed} removed)",
        ),
        ("removed in total", report.removed_total),
        ("reclaimed", format_bytes(report.reclaimed_bytes)),
    ]
    if report.refusals:
        rows.append(("sweeps stepped aside", report.refusals))
    return rows


def _tree_bytes(directory: Path) -> int:
    """Return the bytes held under *directory*, best effort, measured before it is removed.

    A retention sweep claims the sizes of the files it deleted as reclaimed space: that is
    what the operator can check against the folder that thinned, not the filesystem's free
    space, which any other process can move underneath the measurement.
    """
    total = 0
    for root, _dirs, names in os.walk(directory):
        for name in names:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total
