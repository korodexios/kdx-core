"""Audit log: who asked the control plane to act, what they asked for, and how it ended.

Every action that crosses the control plane - a command (in the foreground or as a job),
a reload, a stop, and every refusal of one (a wrong token, a role too weak, a command
kept to the terminal) - becomes one JSON line in '<durable_dir>/audit.jsonl'. Reads are
not recorded: the log answers "who changed something", and polling dashboards would
bury that answer.

The file is append-only from the daemon's side and rotates at ``max_bytes`` into
'audit.jsonl.1' (one generation kept), so it can never fill a disk. Commands an operator
runs directly in a terminal on the host do not pass through here - they need shell
access to the machine, which is a stronger right than any role.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, Final

from .. import jsonio
from ..config.layered import redact_value
from ..config.secret_names import is_secret_key
from ..config.url_secrets import mask_url_credentials
from ..owner_only import private_parents
from ..paths import restrict_to_owner
from .typed_secrets import Strict, hide_undeclared, known_flags, mask_tokens
from .users import Caller

AUDIT_FILE_NAME: Final[str] = "audit.jsonl"
DEFAULT_MAX_BYTES: Final[int] = 5 * 1024 * 1024
_LOG = logging.getLogger("kdx.audit")


def _own_line(path: Path, line: str) -> str:
    """Return *line*, on a line of its own when the file does not end with a newline."""
    with path.open("rb") as handle:
        if not handle.seek(0, os.SEEK_END):
            return line
        handle.seek(-1, os.SEEK_END)
        return line if handle.read(1) == b"\n" else "\n" + line


class AuditLog:
    """Appends audit records as JSON lines; safe to call from any thread."""

    def __init__(self, path: Path, *, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        self.path = Path(path)
        self.max_bytes = max(1024, int(max_bytes))
        self._lock = threading.Lock()
        self.records = 0
        self.failures = 0
        self._lost = 0  # records lost in the outage going on now
        self._tail_unknown = True  # another process may have died in the middle of a write

    def record(
        self,
        action: str,
        *,
        caller: Caller | None,
        outcome: str,
        command: str = "",
        detail: Any = None,
        address: str = "",
    ) -> None:
        """Append one record; a disk problem is counted, never raised into the request."""
        entry: dict[str, Any] = {
            "at": round(time.time(), 3),
            "action": action,
            "outcome": mask_command(outcome),  # an error may quote the arguments back
            "user": caller.name if caller is not None else None,
            "role": caller.role if caller is not None else None,
        }
        failed = failed_outcome(outcome)  # not plainly run: a secret command's tokens all go
        if command:
            entry["command"] = mask_command(command, failed)
        if detail is not None:
            entry["detail"] = redact_detail(detail, _known_flags(command, detail, failed))
        if address:
            entry["address"] = address
        line = json.dumps(entry, default=str, sort_keys=True) + "\n"
        with self._lock:
            try:
                self._append(line)
                self._written()
            except OSError as exc:
                self._failed(exc)

    def _append(self, line: str) -> None:
        self._rotate_if_full(len(line))
        fresh = not self.path.exists()
        private_parents(self.path.parent)
        if fresh:  # owner-only before the first record, not after it
            self.path.touch(mode=0o600)
            restrict_to_owner(self.path)
        if self._tail_unknown:  # a torn record must not swallow this one too
            line = _own_line(self.path, line)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)

    def _written(self) -> None:
        self._tail_unknown = False
        self.records += 1
        if self._lost:
            _LOG.warning("audit log is written again; %d record(s) were lost", self._lost)
            self._lost = 0

    def _failed(self, exc: OSError) -> None:
        # Counted, never raised into the request; said once per outage, not once per record.
        self._tail_unknown = True
        self.failures += 1
        self._lost += 1
        if self._lost == 1:
            _LOG.error(
                "audit log %s cannot be written (%s); control-plane actions go "
                "unrecorded until it can",
                self.path,
                exc.strerror or exc,
            )

    def _rotate_if_full(self, incoming: int) -> None:
        try:
            size = self.path.stat().st_size
        except OSError:
            return
        if size + incoming <= self.max_bytes:
            return
        os.replace(str(self.path), str(self.path.with_name(self.path.name + ".1")))

    def as_dict(self) -> dict[str, Any]:
        return {"path": str(self.path), "records": self.records, "failures": self.failures}


_SUCCESS = re.compile(r"ok|exit -?\d+|started .+|(?:finished|cancelled) exit .+|status 2\d\d")


def failed_outcome(outcome: str) -> bool:
    """Return True unless *outcome* is one of the known successes (strict by default).

    Whatever route recorded it ('refused ...', 'denied: ...', 'failed: ...', 'status 403', a new
    wording), a call that did not plainly run gets the strict masking of a failed secret command.
    The successes are 'ok', 'exit N', 'started ID', 'finished|cancelled exit N' and 'status 2xx'.
    """
    return _SUCCESS.fullmatch(str(outcome)) is None


def mask_command(command: str, failed: bool = False) -> str:
    """Return a command string with secret flags and URL passwords masked, word by word.

    A command may carry its arguments inline ('deploy push --token VALUE'), not only in
    'args', so the recorded string gets the same masking as an argv list. When the command was
    refused or did not parse (*failed*) and has a secret argument, only its path and the names
    of its declared options stay (see ``typed_secrets.hide_undeclared``).
    """
    words = str(command).split()
    return " ".join(mask_argv(words, known_flags(words) if failed else None))


def rpc_answer(command: str) -> Callable[..., tuple[int, dict[str, Any]]]:
    """Return a maker of rpc answers: ``answer(404, error=...)`` echoes *command* masked.

    The command is masked when the answer is made, not before the call, so a secret command
    the call has just taught ``typed_secrets`` about is masked in its first answer too.
    """

    def answer(status: int, **fields: Any) -> tuple[int, dict[str, Any]]:
        failed = status not in (200, 202)
        return status, {"ok": status < 400, "command": mask_command(command, failed), **fields}

    return answer


def mask_argv(argv: Iterable[str], strict: Strict | None = None) -> list[str]:
    """Return *argv* with the values of secret flags and the passwords in URLs masked."""
    return [str(mask_url_credentials(word)) for word in redact_detail(list(argv), strict)]


def _known_flags(command: str, detail: Any, failed: bool) -> Strict | None:
    """Return the flags of the secret command a record names, its argv words included.

    The argv is the 'argv' of a mapping detail, or the detail itself when it is a list (as
    MCP records it); either way the path words in the command string are not in it.
    """
    words = str(command).split()
    argv = detail.get("argv") if isinstance(detail, Mapping) else detail
    if isinstance(argv, list | tuple):
        words.extend(str(word) for word in argv)
    found = known_flags(words) if failed else None
    if found is None or not isinstance(detail, Mapping | list | tuple):
        return found
    return found._replace(skip=max(0, found.skip - len(str(command).split())))  # path words in argv


def redact_detail(detail: Any, strict: Strict | None = None) -> Any:
    """Return *detail* with every value under a secret-looking key masked.

    The audit records the arguments a command was sent with; a '--password' or
    'api_token' among them must not land in a log any admin can read. Keys are judged by
    the same rule that masks the configuration ('password', 'token', 'secret', ...). In an
    argv list the value of a secret-looking flag ('--token VALUE', '--token=VALUE') is
    masked as well, and so is the value of a shortened sensitive flag ('--pass VALUE' for
    '--password'; see ``typed_secrets``). *strict* holds the rules of a refused command that has a
    secret argument: all but its path and option names is hidden (see ``typed_secrets``). In a
    mapping that means every value: the keys stay, and only an 'argv' list is read token by
    token, so a mistyped key ('pasword') does not keep its value either.
    """
    if isinstance(detail, Mapping):
        return {key: _mapping_value(str(key), value, strict) for key, value in detail.items()}
    if isinstance(detail, list | tuple):
        tokens = hide_undeclared(detail, strict) if strict else mask_tokens(list(detail))
        return [redact_detail(item) for item in tokens]
    return detail


def _mapping_value(key: str, value: Any, strict: Strict | None) -> Any:
    if is_secret_key(key) or (strict and not (key == "argv" and isinstance(value, list | tuple))):
        return redact_value(value)
    return redact_detail(value, strict)


def shown_to(caller: Any, detail: Any) -> Any:
    """Return *detail* whole for an operator or above; anyone less sees secret values masked.

    A viewer reads the queue and the live events; what a task or an event carries under a
    secret-looking key ('password', 'token', ...) is masked for it, as in the audit. An
    unknown caller (None) is treated as the lowest role.
    """
    return detail if caller is not None and caller.allows("operator") else redact_detail(detail)


def read_audit(
    path: Path, *, limit: int = 50, user: str = "", action: str = ""
) -> list[dict[str, Any]]:
    """Return the newest *limit* records of the log at *path*, oldest first, filtered.

    The rotated generation is read first, so a filter that matches little still reaches
    back across one rotation. A line that does not parse is skipped, not fatal.
    """
    wanted: deque[dict[str, Any]] = deque(maxlen=max(1, int(limit)))
    for candidate in (path.with_name(path.name + ".1"), path):
        for entry in _entries(candidate):
            if user and entry.get("user") != user:
                continue
            if action and entry.get("action") != action:
                continue
            wanted.append(entry)
    return list(wanted)


def _entries(path: Path) -> Iterable[dict[str, Any]]:
    try:
        handle = path.open(encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            try:
                entry = jsonio.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                yield entry
