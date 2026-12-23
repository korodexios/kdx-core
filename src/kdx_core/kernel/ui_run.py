"""The ``run`` panel: a job somebody waits for, its steps in words, and how far it is.

Declared by a module; ``cancel`` and ``retry`` are commands of the project and may name the job
(``{id}``) and, for a retry, the step that failed (``{step}``)::

    [[ui.panels]]
    id = "work"
    type = "run"
    source = "/api/v1/scans/run"
    cancel = { command = "scans cancel", args = { job = "{id}" } }
    retry = { command = "scans retry", args = { job = "{id}", step = "{step}" } }

and answered by its route with the functions below::

    run(
        "Page 7 of 12 is being translated",
        [step("load", "Load 12 pages", state="done"),
         step("translate", "Translate", state="running", note="page 7 of 12"),
         step("build", "Build the document")],
        job="job-12", bar=progress(6, 12, left=300, keeps="Six finished pages stay."),
    )

A step that failed stays open with its reason; the log is folded until somebody asks for it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from .ui_overview import OverviewError, amount, checked_state, one_line

MAX_STEPS = 60
MAX_LOG = 20_000
DEFAULT_REFRESH = 3
BUTTONS = {"cancel": ("id",), "retry": ("id", "step")}
"""The two buttons, and what their arguments may name."""
_STEP = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_NAMED = re.compile(r"\{([^{}]*)\}")


class RunError(OverviewError):
    """A part of the answer was not acceptable; the message says which one and why."""


def step(
    step_id: str, label: str, *, state: str = "", note: str = "", reason: str = ""
) -> dict[str, Any]:
    """Return one step; no *state* means it has not begun. *reason* says why it failed."""
    if not _STEP.match(str(step_id)):
        raise RunError(f"step id {step_id!r} must be 1-64 of letters, digits and . : - _")
    found: dict[str, Any] = {"id": str(step_id), "label": one_line(label, f"step {step_id!r}")}
    if checked_state(state, f"step {step_id!r}"):
        found["state"] = state
    if note:
        found["note"] = one_line(note, f"the note of step {step_id!r}")
    if reason:
        if state != "error":
            raise RunError(f"step {step_id!r}: a reason belongs to a step in the state 'error'")
        found["reason"] = str(reason).strip()[:MAX_LOG]
    return found


def progress(
    done: float, total: float, *, left: float | None = None, keeps: str = "", log: str = ""
) -> dict[str, Any]:
    """Return the bar: *done* of *total*, and *left*, the seconds it still needs.

    Give *left* only when there is something to count it from: a wrong guess is worse than none.
    With a *total* of 0 no bar is drawn. *keeps* says what stays when somebody cancels, *log* are
    the last lines the work wrote.
    """
    whole = amount(total, "total")
    found: dict[str, Any] = {"done": min(amount(done, "done"), whole), "total": whole}
    if left is not None:
        found["left"] = amount(left, "left")
    if keeps:
        found["keeps"] = one_line(keeps, "keeps")
    if log:
        found["log"] = str(log)[-MAX_LOG:]
    return found


def run(
    sentence: str,
    steps: Sequence[dict[str, Any]] = (),
    *,
    state: str = "running",
    job: str = "",
    bar: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the whole answer.

    *job* names the work for the buttons, *bar* comes from :func:`progress`.
    """
    if len(steps) > MAX_STEPS:
        raise RunError(f"{len(steps)} steps; the limit is {MAX_STEPS}")
    if len({item["id"] for item in steps}) != len(steps):
        raise RunError("two steps have one id")
    answer: dict[str, Any] = {
        "sentence": one_line(sentence, "the sentence"),
        "state": checked_state(state, "the run") or "running",
        "steps": list(steps),
        **(bar or {}),
    }
    if job:
        answer["id"] = one_line(job, "job")
    return answer


def declare(raw: Mapping[str, Any], panel: dict[str, Any], build: Any, ident: str) -> bool:
    """Validate a ``run`` panel: a source, and the commands behind its two buttons."""
    from .ui_manifest import _args, _command_ok, _source  # late: ui_manifest imports this module

    if not _source(raw, panel, build, ident):
        return False
    panel["refresh"] = panel["refresh"] or DEFAULT_REFRESH
    for name, known in BUTTONS.items():
        given = raw.get(name)
        if given is None:
            continue
        command = _command_ok(given.get("command"), build, ident) if _table(given) else None
        if command is None:
            build.issue(f"{name} must be a table: {{ command = ..., args = {{ ... }} }}", ident)
            continue
        args = _args(given.get("args"))
        named = {found for text in args.values() for found in _NAMED.findall(str(text))}
        if stray := sorted(named - set(known)):
            allowed = " and ".join(f"{{{item}}}" for item in known)
            build.issue(f"{name}: {{{stray[0]}}} is not known here; use {allowed}", ident)
            continue
        panel[name] = {"command": command, "args": args}
    return True


def _table(value: Any) -> bool:
    return isinstance(value, Mapping)


__all__ = ["RunError", "progress", "run", "step"]
