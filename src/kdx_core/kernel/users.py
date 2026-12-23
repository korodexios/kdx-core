"""Named users with roles: who may read, run, or administer a chassis over its control plane.

One shared token is one operator. A team needs each person to hold a token of their own,
with only the rights their work calls for, and a record of who did what. This module is
that store: users live in '<durable_dir>/users.json', each with a role and the SHA-256 of
a token that is shown exactly once, when it is minted. The file never holds a token in
clear, so a copy of it lets no one in; it is restricted to its owner all the same.

Roles are ordered - ``viewer`` < ``contributor`` < ``operator`` < ``admin``:

- viewer: status, logs, configuration, events, jobs - reading only;
- contributor: also calls the module routes that declare ``role="contributor"`` (a
  drop-box: hand something in, operate nothing); runs no command;
- operator: also runs module commands, in the foreground or as jobs;
- admin: also runs commands marked 'danger', reloads, stops the daemon.

The shared ``core.ipc.token`` keeps working and acts as the built-in admin ``owner``, so
a single-person setup needs no user file at all. Users are managed in the terminal
('kdx users ...'), which edits the file directly; a running daemon notices the change on
the next request. Every role runs with the daemon's own operating-system account: roles
decide what the control plane lets a caller ask for, not what the process may touch.
"""

from __future__ import annotations

import contextlib
import hmac
import secrets
import threading
import time
from collections.abc import Iterator, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from email.message import Message
from pathlib import Path
from typing import Any, Final

from .. import jsonio
from ..fsio import atomic_write_text
from .locks import NamedLock
from .passwords import check_strength, hash_password
from .token_paths import clean_paths
from .token_usage import USAGE_FILE_NAME, UsageLog
from .user_names import (
    NAME_PATTERN as NAME_PATTERN,
)
from .user_names import (
    OWNER_NAME as OWNER_NAME,
)
from .user_names import (
    ROLES as ROLES,
)
from .user_names import AdminExists, LastAdmin, UsersDamaged
from .user_names import (
    UserError as UserError,
)
from .user_names import (
    validate_name as validate_name,
)
from .user_names import (
    validate_role as validate_role,
)
from .user_records import UserRecord as UserRecord
from .user_records import damaged_message, parse_records, records_text
from .user_records import hash_token as hash_token

AGENT_NAME: Final[str] = "mcp-agent"
"""The name an AI agent is audited under, when it acts through the shared token."""
AGENT_HEADER: Final[str] = "X-Kdx-Agent"
"""Sent by 'kdx mcp serve' when it delegates to a daemon. A label for the audit log, not a
right: it never adds one, and a named user keeps their own name."""

USERS_FILE_NAME: Final[str] = "users.json"
WRITE_LOCK_TIMEOUT: Final[float] = 10.0
"""Seconds a writer waits for another process editing the same users file."""
TOKEN_BYTES: Final[int] = 32


def role_rank(role: str) -> int:
    """Return the position of *role* in ROLES; an unknown role ranks below viewer."""
    try:
        return ROLES.index(str(role))
    except ValueError:
        return -1


def role_allows(role: str, required: str) -> bool:
    """Return True when *role* holds at least the rights of *required*."""
    return role_rank(role) >= role_rank(required) >= 0


@dataclass(frozen=True, slots=True)
class Caller:
    """Who is asking, as the control plane established it for one request."""

    name: str
    role: str
    source: str = "token"
    """'shared' for core.ipc.token, 'user' for a named user, 'anonymous' with auth off."""
    paths: tuple[str, ...] = ()
    """The only path prefixes this caller's token opens (token_paths.py); empty: no limit."""
    holder: str = ""
    """The person's own role when *role* is an agent's ceiling: it decides what they may read."""
    proof: str = field(default="", repr=False, compare=False)
    """What they showed to be let in (caller_proof.py); never shown to anyone."""
    since: float = field(default=0.0, repr=False, compare=False)
    """When the account was made: a later one of the same name is somebody else."""
    grants: tuple[str, ...] = ()  # what they may read beside the role (read_grants.py)

    def allows(self, required: str) -> bool:
        """Return True when this caller holds at least *required*."""
        return role_allows(self.role, required)

    @property
    def full_admin(self) -> bool:
        """Return True for an admin whose token has no limit of paths.

        Ask this, not ``allows("admin")``, before a caller acts for somebody else or changes who
        may do what: an admin limited to some paths could lift the limit that way.
        """
        return self.role == ROLES[-1] and not self.paths

    def capped(self, ceiling: str) -> Caller:
        """Return this caller with at most *ceiling*'s rights (an agent's ceiling); never more."""
        if role_allows(ceiling, self.role):
            return self
        return replace(self, role=ceiling, holder=self.holder or self.role)

    def as_dict(self) -> dict[str, Any]:
        view: dict[str, Any] = {"name": self.name, "role": self.role, "source": self.source}
        limits = {"paths": list(self.paths), "grants": list(self.grants)}
        return {**view, **{key: items for key, items in limits.items() if items}}


def caller_of(user: UserRecord) -> Caller:
    """Return *user* as a caller, with the limit of their token: the one way to make one."""
    return Caller(user.name, user.role, "user", user.paths, "", "", user.created_at, user.grants)


def agent_headers(agent: bool) -> dict[str, str]:
    """Return the header a delegating agent adds to its requests; none for anyone else."""
    return {AGENT_HEADER: "mcp"} if agent else {}


def label_agent(caller: Caller | None, headers: Message) -> Caller | None:
    """Return the shared token's caller under the agent's name when the request says so."""
    if headers.get(AGENT_HEADER) and caller is not None and caller.source == "shared":
        return replace(caller, name=AGENT_NAME)
    return caller


_CALLER: ContextVar[Caller | None] = ContextVar("kdx_caller", default=None)


def current_caller() -> Caller | None:
    """Return the caller of the control-plane request this thread is serving, if any."""
    return _CALLER.get()


@contextlib.contextmanager
def acting_as(caller: Caller | None) -> Iterator[None]:
    """Run the block on behalf of *caller*; the chassis reads it to authorize and audit."""
    token = _CALLER.set(caller)
    try:
        yield
    finally:
        _CALLER.reset(token)


_REMOTE: ContextVar[tuple[str, Any] | None] = ContextVar("kdx_remote_request", default=None)


@contextlib.contextmanager
def from_control_plane(peer: str = "", headers: Any = None) -> Iterator[None]:
    """Mark the block as serving a control-plane request (anonymous or not) from *peer*."""
    token = _REMOTE.set((peer, headers or {}))
    try:
        yield
    finally:
        _REMOTE.reset(token)


def control_plane_request() -> tuple[str, Any] | None:
    """Return (peer, headers) of the control-plane request being served; None in a terminal."""
    return _REMOTE.get()


def rpc_refusal(caller: Caller | None, required: str, command: str) -> str:
    """Return why *caller* may not run 'kdx *command*', or '' when it may.

    No caller means a terminal on the daemon's own machine, which may run anything - unless the
    call comes from the control plane: an anonymous request that reached a module route opened
    with 'auth=False' must not run a command with full rights.
    """
    if caller is None:
        if _REMOTE.get() is not None:
            return (
                f"'kdx {command}' needs a signed-in caller; this control-plane request "
                "presented no token"
            )
        return ""
    if not caller.allows(required):
        return f"'kdx {command}' needs the {required} role; {caller.name} is {caller.role}"
    return ""


class UserStore:
    """Reads and writes '<durable_dir>/users.json'; safe across threads and processes.

    Writes go to a sibling file restricted to its owner and are renamed into place, so a
    daemon reading the file never sees half of it. Every change is a read-modify-write
    under an advisory lock on '<file>.lock', so two terminals editing users at once
    cannot lose each other's change. Reads are cached on the file's identity and
    modification stamp, so a 'kdx users add' in another terminal reaches a running
    daemon on its next request without a reload.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._stamp: tuple[int, int, int] | None = None
        self._users: dict[str, UserRecord] = {}
        self.skipped = 0  # records the last read could not use; setup never reopens over them
        self.usage = UsageLog(self.path.with_name(USAGE_FILE_NAME))  # last use, batched

    def users(self) -> list[UserRecord]:
        """Return every stored user, sorted by name."""
        with self._lock:
            self._refresh()
            return sorted(self._users.values(), key=lambda user: user.name)

    def get(self, name: str) -> UserRecord | None:
        with self._lock:
            self._refresh()
            return self._users.get(str(name))

    def add(
        self,
        name: str,
        role: str,
        password: str | None = None,
        *,
        unless_admin: bool = False,
        paths: Sequence[str] = (),
    ) -> str:
        """Create *name* with *role*; return the new token, which is never stored in clear.

        With *paths* the token opens only those path prefixes (token_paths.py).
        """
        clean, limits = validate_name(name), clean_paths(list(paths))
        validate_role(role)
        hashed = hash_password(check_strength(password)) if password else ""
        with self._editing():
            if unless_admin and any(u.role == "admin" for u in self._users.values()):
                raise AdminExists("setup is already done; sign in")
            if clean in self._users:
                raise UserError(
                    f"user {clean!r} already exists; 'kdx users rotate {clean}' issues a new token"
                )
            token = secrets.token_urlsafe(TOKEN_BYTES)
            self._users[clean] = UserRecord(
                clean, role, hash_token(token), time.time(), password_hash=hashed, paths=limits
            )
            self._write()
        return token

    def remove(self, name: str, *, keep_admin: bool = False) -> None:
        """Delete *name*; with *keep_admin* refuse (LastAdmin) to delete the only admin."""
        with self._editing():
            if str(name) not in self._users:
                raise UserError(f"no user named {name!r}")
            self._keep_an_admin(str(name), "", keep_admin)
            del self._users[str(name)]
            self._write()
        from .ui_prefs import PrefsStore  # only here: every command imports this module

        PrefsStore(self.path.with_name("ui")).forget(str(name))  # nobody inherits them

    def rotate(self, name: str, grace: float = 0.0) -> str:
        """Replace the token of *name*; the old one keeps working *grace* seconds (0: none)."""
        with self._editing():
            user = self._users.get(str(name))
            if user is None:
                raise UserError(f"no user named {name!r}")
            token = secrets.token_urlsafe(TOKEN_BYTES)
            kept = grace > 0
            self._users[user.name] = replace(
                user,
                token_hash=hash_token(token),
                old_hash=user.token_hash if kept else "",
                old_until=time.time() + grace if kept else 0.0,
            )
            self._write()
        return token

    def set_role(self, name: str, role: str, *, keep_admin: bool = False) -> UserRecord:
        """Give *name* *role*; with *keep_admin* refuse (LastAdmin) to demote the only admin."""
        validate_role(role)
        with self._editing():
            user = self._users.get(str(name))
            if user is None:
                raise UserError(f"no user named {name!r}")
            self._keep_an_admin(user.name, role, keep_admin)
            updated = replace(user, role=role)
            self._users[user.name] = updated
            self._write()
        return updated

    def update(self, name: str, **changes: Any) -> UserRecord:
        """Replace fields of the stored user *name*; UserError when there is no such user."""
        with self._editing():
            user = self._users.get(str(name))
            if user is None:
                raise UserError(f"no user named {name!r}")
            self._users[user.name] = updated = replace(user, **changes)
            self._write()
        return updated

    def enable(self, name: str) -> UserRecord:
        """Wake a token the idle limit switched off: now counts as its newest use."""
        with self._editing():
            user = self._users.get(str(name))
            if user is None:
                raise UserError(f"no user named {name!r}")
            self._users[user.name] = updated = replace(user, enabled_at=time.time())
            self._write()
        return updated

    def authenticate(self, token: str | None) -> UserRecord | None:
        """Return the user *token* belongs to, comparing every hash in constant time."""
        found = self.match(token)
        return found[0] if found is not None else None

    def match(self, token: str | None) -> tuple[UserRecord, bool] | None:
        """Return the user *token* belongs to, and True when it is a rotated-out token.

        A replaced token counts only until its 'old_until'; every hash is compared.
        """
        presented = str(token or "")
        if not presented:
            return None
        digest, now = hash_token(presented), time.time()
        found: tuple[UserRecord, bool] | None = None
        for user in self.users():
            if hmac.compare_digest(digest, user.token_hash):
                found = (user, False)
            if hmac.compare_digest(digest, user.old_hash or "-") and now < user.old_until:
                found = (user, True)
        return found

    def _keep_an_admin(self, name: str, new_role: str, keep_admin: bool) -> None:
        """Inside _editing: refuse when *name* is the last admin and would stop being one."""
        if not keep_admin or new_role == "admin" or not self._users[name].full_admin:
            return
        if not any(u.full_admin and u.name != name for u in self._users.values()):
            raise LastAdmin(f"{name!r} is the last admin; make another admin first")

    def file_lock(self) -> NamedLock:
        """Return the cross-process lock every writer of the file holds ('<file>.lock')."""
        return NamedLock(self.path.with_name(self.path.name + ".lock"), name="users")

    @contextlib.contextmanager
    def _editing(self) -> Iterator[None]:
        """Hold the thread lock and the cross-process file lock, on a fresh read."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            guard = self.file_lock()
            guard.acquire(timeout=WRITE_LOCK_TIMEOUT)
            try:
                # Another process may have written since the last read; the stamp says so.
                self._refresh()
                if self.skipped:  # writing back would drop the unreadable records for good
                    raise UsersDamaged(damaged_message(self.path, self.skipped))
                yield
            finally:
                guard.release()

    def _refresh(self) -> None:
        try:
            stat = self.path.stat()
        except OSError:
            self._stamp, self._users, self.skipped = None, {}, 0
            return
        # A rename-into-place write is a new file: its inode changes even when a rotated
        # token leaves the size alone and a coarse clock leaves the time alone.
        stamp = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if stamp == self._stamp:
            return
        try:
            raw = jsonio.load_path(self.path)
        except (OSError, ValueError) as exc:
            raise UserError(f"cannot read {self.path}: {exc}") from exc
        self._users, self.skipped = parse_records(raw)
        self._stamp = stamp

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.path, records_text(self._users.values()), private=True)
        stat = self.path.stat()
        self._stamp = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
