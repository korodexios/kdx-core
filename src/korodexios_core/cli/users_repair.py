"""'kdx users repair': rescue a users file with unreadable records, never losing a readable one.

The store refuses every write while ``users.json`` holds a record it cannot read (writing back
would drop it, and a dropped admin would reopen first-account setup). This command reads the
file the way the store does and lists the records it keeps and the ones it cannot read, with
the reason and never a hash. After a yes (or ``--yes``) it holds the store's lock, checks the
file did not change meanwhile, copies the original to ``users.json.bad-<UTC time>`` (owner-only)
and then writes the kept records in its place in one step, so the file is never missing. An
undamaged file is left exactly as it is.
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, cast

from .. import jsonio
from ..constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ..fsio import atomic_write_bytes, atomic_write_text
from ..kernel.cli_contract import CliCommand, CliRequest
from ..kernel.i18n import N_
from ..kernel.user_records import Unreadable, UserRecord, read_records, records_text
from ..kernel.users import WRITE_LOCK_TIMEOUT, UserError, UserStore
from .render import tr, write_line

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..kernel.chassis import Chassis


@dataclass(frozen=True)
class RepairPlan:
    """What a repair keeps and what it cannot read, for the exact bytes it was made from."""

    original: bytes
    kept: list[UserRecord] = field(default_factory=list)
    unreadable: list[Unreadable] = field(default_factory=list)


def plan_repair(original: bytes) -> RepairPlan:
    """Read *original* like the store does; text that is no JSON at all keeps nothing."""
    try:
        raw = jsonio.loads(original.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return RepairPlan(original, [], [Unreadable(0, "", "not-json", str(exc)[:120])])
    users, bad = read_records(raw)
    return RepairPlan(original, list(users.values()), bad)


def backup_path(path: Path, now: float) -> Path:
    """Return '<name>.bad-<UTC time>' next to *path*, numbered when that name is taken.

    The name is built by hand: ``Path.with_suffix`` would cut 'users.json' at its dot.
    """
    stem = f"{path.name}.bad-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(now))}"
    candidate, number = path.with_name(stem), 1
    while candidate.exists():
        number += 1
        candidate = path.with_name(f"{stem}-{number}")
    return candidate


_NOTHING_KEPT = N_(
    "no record is readable, so nothing was written and the file stays as it is: put back "
    "users.json from a backup, or move it aside and make an admin with "
    "'kdx users add NAME --role admin --password'"
)


def apply_repair(store: UserStore, plan: RepairPlan, now: float) -> Path:
    """Keep the original aside, then write the kept records; return the original's new path.

    UserError when *plan* keeps nothing, or the file changed since *plan* was made: nothing
    is written then.
    """
    path = Path(store.path)
    if not plan.kept:
        raise UserError(tr(_NOTHING_KEPT))
    guard = store.file_lock()
    guard.acquire(timeout=WRITE_LOCK_TIMEOUT)
    try:
        if path.read_bytes() != plan.original:
            raise UserError(
                tr(
                    "{path} changed while you were deciding; nothing was written: run "
                    "'kdx users repair' again",
                    path=path,
                )
            )
        backup = backup_path(path, now)
        atomic_write_bytes(backup, plan.original, private=True)
        atomic_write_text(path, records_text(plan.kept), private=True)
    finally:
        guard.release()
    return backup


def _reason(entry: Unreadable) -> str:
    words = {
        "not-json": tr("the file is not readable JSON ({detail})", detail=entry.detail),
        "no-list": tr("the file holds no list of users"),
        "not-a-record": tr("not a record"),
        "missing": tr("the field {field} is missing", field=entry.detail),
        "invalid": tr("a value is not valid ({detail})", detail=entry.detail),
        "twice": tr("the name is listed twice; the first record is kept"),
    }
    return words.get(entry.kind, entry.kind)


def _show(path: Path, plan: RepairPlan) -> None:
    write_line(
        f"{TAG_NOTE} " + tr("{path}: records kept: {count}", path=path, count=len(plan.kept))
    )
    for user in plan.kept:
        write_line(f"    {user.name} ({user.role})")
    write_line(
        f"{TAG_ERROR} "
        + tr("{path}: unreadable records: {count}", path=path, count=len(plan.unreadable))
    )
    for entry in plan.unreadable:
        where = [tr("record {number}", number=entry.position)] if entry.position else []
        where += [f"'{entry.name}'"] if entry.name else []
        write_line(
            "    " + ": ".join([" ".join(where), _reason(entry)] if where else [_reason(entry)])
        )
    if plan.kept and not any(user.role == "admin" for user in plan.kept):
        write_line(
            f"{TAG_ERROR} "
            + tr(
                "no admin is kept: the console offers first-account setup again; make an admin "
                "at once with 'kdx users add NAME --role admin --password'"
            )
        )


def _agreed(request: CliRequest, question: str) -> bool | None:
    """True after --yes or a yes; False after a no; None when nobody can be asked."""
    if request.flag("yes"):
        return True
    from .ux import UserExperience

    ux = UserExperience(request.context.config)
    if not (ux.is_interactive() and sys.stdin is not None and sys.stdin.isatty()):
        return None
    return ux.confirm(question, default=False)


def _repair(request: CliRequest) -> int:
    chassis = cast("Chassis", request.options.get("chassis") or request.context.chassis)
    store = chassis.users
    if store is None:  # pragma: no cover - the chassis always attaches one
        raise UserError("this chassis has no user store")
    path = Path(store.path)
    if not path.is_file():
        write_line(f"{TAG_OK} " + tr("there is no {path}: nothing to repair", path=path))
        return int(ExitCode.SUCCESS)
    plan = plan_repair(path.read_bytes())
    if not plan.unreadable:
        write_line(f"{TAG_OK} " + tr("{path} reads whole: nothing to repair", path=path))
        return int(ExitCode.SUCCESS)
    _show(path, plan)
    if not plan.kept:
        write_line(f"{TAG_ERROR} " + tr(_NOTHING_KEPT))
        return int(ExitCode.ERROR)
    question = tr(
        "Write the readable records (count: {count}) and keep the original as {name}?",
        count=len(plan.kept),
        name=f"{path.name}.bad-<UTC>",
    )
    agreed = _agreed(request, question)
    if agreed is None:
        write_line(
            f"{TAG_ERROR} " + tr("nothing was written: run 'kdx users repair --yes' to write")
        )
        return int(ExitCode.ERROR)
    if not agreed:
        write_line(f"{TAG_NOTE} " + tr("nothing was changed"))
        return int(ExitCode.SUCCESS)
    return _write(store, plan)


def _write(store: UserStore, plan: RepairPlan) -> int:
    path = Path(store.path)
    try:
        backup = apply_repair(store, plan, time.time())
    except (UserError, OSError) as exc:
        write_line(f"{TAG_ERROR} {exc}")
        return int(ExitCode.ERROR)
    write_line(
        f"{TAG_OK} "
        + tr(
            "{path} now holds the readable records (count: {count}); the original is kept as "
            "{backup}",
            path=path,
            count=len(plan.kept),
            backup=backup,
        )
    )
    return int(ExitCode.SUCCESS)


def repair_command() -> CliCommand:
    """Return 'kdx users repair' (the global --yes writes without asking)."""
    return CliCommand(
        name="repair",
        help="Rescue a damaged users file: keep every readable record, set the original aside.",
        handler=_repair,
        group="core",
        remote=False,
    )
