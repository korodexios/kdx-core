"""'kdx users' and 'kdx audit': manage who may use the control plane, and see what they did.

Both work on files under the durable directory, so they need shell access to the host -
which is the point: whoever can run them already owns the machine. A running daemon
picks up a user change on its next request; no reload, no restart.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from ..config.ui_fields import front_page
from ..constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ..kernel.audit import AUDIT_FILE_NAME, read_audit
from ..kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ..kernel.passwords import PasswordError
from ..kernel.token_paths import clean_paths
from ..kernel.user_passwords import NOT_FOR_OWNER, set_password
from ..kernel.users import OWNER_NAME, ROLES, UserError, UserStore, validate_name
from ..security.level import policy_for
from ..validate import parse_duration
from .password_prompt import ask_new_password
from .render import dump_json, print_key_values, print_table, tr, write_line
from .users_grant import change_rights, grant_commands
from .users_list import list_users, when
from .users_repair import repair_command

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..kernel.chassis import Chassis

JSON_ARG = CliArgument(("--json",), dest="as_json", action="store_true", help="Emit JSON.")
NAME_ARG = CliArgument(("name",), metavar="NAME", help="User name (a-z, 0-9, '.', '_', '-').")
GRACE_ARG = CliArgument(
    ("--grace",),
    dest="grace",
    metavar="DURATION",
    help="How long the old token keeps working, e.g. 7d, 12h [by level].",
)
ROLE_HELP = f"Role: {', '.join(ROLES)}."
ROLE_ARG = CliArgument(("role",), metavar="ROLE", choices=ROLES, help=ROLE_HELP)
ROLE_OPTION = CliArgument(("--role",), choices=ROLES, default="operator", help=ROLE_HELP)
PASSWORD_ARG = CliArgument(
    ("--password",),
    dest="password",
    action="store_true",
    help="Ask for a console password (twice) and set it.",
)
PASSWORD_STDIN_ARG = CliArgument(
    ("--password-stdin",),
    dest="password_stdin",
    action="store_true",
    help="Read the console password from one line of stdin.",
)
PASSWORD_ARGS = (PASSWORD_ARG, PASSWORD_STDIN_ARG)
ONLY_ARG = CliArgument(
    ("--only",),
    dest="only",
    action="append",
    metavar="PATH",
    help="The token opens only this path and what is below it (repeatable) [everything].",
)
NOW_ARG = CliArgument(
    ("--now",), dest="now", action="store_true", help="Stop the old token at once (it leaked)."
)


def users_command() -> CliCommand:
    """Return the 'kdx users' command group."""
    return CliCommand(
        name="users",
        help="Manage named control-plane users and their roles.",
        group="core",
        subcommands=(
            CliCommand(
                name="list",
                help="List users and their roles.",
                handler=_list,
                group="core",
                args=(JSON_ARG,),
            ),
            CliCommand(
                name="add",
                help="Create a user; prints the new token once.",
                handler=_add,
                group="core",
                args=(NAME_ARG, ROLE_OPTION, ONLY_ARG, *PASSWORD_ARGS, JSON_ARG),
            ),
            _passwd_command(),
            CliCommand(
                name="remove",
                help="Delete a user; their token stops working at once.",
                handler=_remove,
                group="core",
                args=(NAME_ARG,),
            ),
            _rotate_command(),
            CliCommand(
                name="enable",
                help="Wake a token switched off for being unused; now counts as its last use.",
                handler=_enable,
                group="core",
                args=(NAME_ARG,),
            ),
            CliCommand(
                name="role",
                help="Change a user's role.",
                handler=_role,
                group="core",
                args=(NAME_ARG, ROLE_ARG),
            ),
            *grant_commands(NAME_ARG, _grant, _revoke),
            repair_command(),
        ),
    )


def _rotate_command() -> CliCommand:
    return CliCommand(
        name="rotate",
        help="Issue a new token for a user; the old one keeps working for the grace period.",
        handler=_rotate,
        group="core",
        args=(NAME_ARG, GRACE_ARG, NOW_ARG, JSON_ARG),
    )


def _passwd_command() -> CliCommand:
    return CliCommand(
        name="passwd",
        help="Set a user's console password; their other sessions end.",
        handler=_passwd,
        group="core",
        args=(NAME_ARG, PASSWORD_STDIN_ARG),
    )


def audit_command() -> CliCommand:
    """Return 'kdx audit': the newest control-plane actions, newest last."""
    return CliCommand(
        name="audit",
        help="Show who acted over the control plane (commands, jobs, reloads, stops).",
        handler=_audit,
        group="core",
        args=(
            CliArgument(
                ("-n", "--lines"),
                dest="lines",
                type="int",
                default=50,
                maximum=1_000_000,
                help="How many records to show [50].",
            ),
            CliArgument(("--user",), dest="user", help="Only this user's records."),
            CliArgument(
                ("--action",),
                dest="action",
                choices=("rpc", "job", "reload", "shutdown"),
                help="Only this kind of action.",
            ),
            JSON_ARG,
        ),
    )


def _chassis(request: CliRequest) -> Chassis:
    return cast("Chassis", request.options.get("chassis") or request.context.chassis)


def _store(request: CliRequest) -> UserStore:
    store = _chassis(request).users
    if store is None:  # pragma: no cover - the chassis always attaches one
        raise UserError("this chassis has no user store")
    return store


def _run(action: Any) -> int:
    try:
        return int(action())
    except (UserError, PasswordError) as exc:
        write_line(f"{TAG_ERROR} {exc}")
        return int(ExitCode.ERROR)


def _list(request: CliRequest) -> int:
    return _run(lambda: list_users(request, _store(request)))


def _grant(request: CliRequest) -> int:
    return _run(lambda: change_rights(request, _store(request), give=True))


def _revoke(request: CliRequest) -> int:
    return _run(lambda: change_rights(request, _store(request), give=False))


def _show_token(request: CliRequest, name: str, role: str, token: str, verb: str) -> None:
    if request.flag("as_json"):
        dump_json({"name": name, "role": role, "token": token})
        return
    print_key_values([("user", name), ("role", role), ("token", token)])
    write_line(
        f"{TAG_OK} "
        + tr("{verb}; this token is shown only now - hand it over privately", verb=verb)
    )
    write_line(f"{TAG_NOTE} terminal: kdx status --target http://HOST:18123 --token TOKEN")
    if front := front_page(request.context.config):
        write_line(f"{TAG_NOTE} browser:  open http://HOST:18123{front} and paste the token")


def _add(request: CliRequest) -> int:
    def act() -> int:
        name = str(request.option("name"))
        role = str(request.option("role", "operator"))
        store, paths = _store(request), clean_paths(request.option("only") or [])
        if paths and (request.flag("password") or request.flag("password_stdin")):
            raise UserError("a token limited with --only is for a program; it takes no password")
        token = store.add(name, role, _password_for_new(request, store, name), paths=paths)
        _show_token(request, name, role, token, f"user {name} created")
        if paths and not request.flag("as_json"):
            write_line(
                f"{TAG_NOTE} " + tr("this token opens only: {paths}", paths=", ".join(paths))
            )
        return 0

    return _run(act)


def _password_for_new(request: CliRequest, store: UserStore, name: str) -> str:
    """Return the password asked for 'add --password', after the name is known to be free."""
    if not (request.flag("password") or request.flag("password_stdin")):
        return ""
    clean = validate_name(name)
    if store.get(clean) is not None:
        raise UserError(
            f"user {clean!r} already exists; 'kdx users passwd {clean}' sets a password"
        )
    return ask_new_password(request.flag("password_stdin"))


def _passwd(request: CliRequest) -> int:
    def act() -> int:
        name = str(request.option("name"))
        store = _store(request)
        if name == OWNER_NAME:
            raise UserError(NOT_FOR_OWNER)
        user = store.get(name)
        if user is None:
            raise UserError(f"no user named {name!r}")
        if user.paths:
            raise UserError(f"the token of {name!r} is limited to some paths; it takes no password")
        set_password(store, name, ask_new_password(request.flag("password_stdin")))
        write_line(
            f"{TAG_OK} " + tr("password of {name} set; their other sessions ended", name=name)
        )
        return 0

    return _run(act)


MAX_GRACE_DAYS = 365
"""A longer grace is an old token that never ends."""


def _has_admin(store: UserStore) -> bool:
    return any(user.role == "admin" and not user.paths for user in store.users())


def _said_when_no_admin(store: UserStore, before: bool) -> int:
    """Warn when this command took the last admin away; it is allowed here, on the machine."""
    if before and not _has_admin(store):
        write_line(f"{TAG_ERROR} " + tr("no admin is left: nobody can sign in as one any more"))
        write_line(f"{TAG_NOTE} " + tr("make one: kdx users add NAME --role admin --password"))
    return 0


def _remove(request: CliRequest) -> int:
    def act() -> int:
        name = str(request.option("name"))
        store = _store(request)
        before = _has_admin(store)
        store.remove(name)
        write_line(f"{TAG_OK} " + tr("user {name} removed; their token no longer works", name=name))
        return _said_when_no_admin(store, before)

    return _run(act)


def _grace(request: CliRequest) -> float:
    """Return the old token's grace in seconds: --now, --grace, else the level's days."""
    if request.flag("now"):
        return 0.0
    text = str(request.option("grace") or "").strip()
    if not text:
        return float(policy_for(request.context.config).rotate_grace_days * 86_400)
    try:
        seconds = max(0.0, float(parse_duration(text)))
    except ValueError as exc:
        raise UserError(f"--grace {text!r}: {exc}") from exc
    if seconds > MAX_GRACE_DAYS * 86_400:
        raise UserError(f"--grace {text!r}: at most {MAX_GRACE_DAYS} days")
    return seconds


def _rotate(request: CliRequest) -> int:
    def act() -> int:
        name = str(request.option("name"))
        store = _store(request)
        token = store.rotate(name, _grace(request))
        user = store.get(name)
        until = user.old_until if user else 0.0
        if request.flag("as_json"):
            dump_json(
                {
                    "name": name,
                    "role": user.role if user else "-",
                    "token": token,
                    "old_until": round(until, 3),
                }
            )
            return 0
        _show_token(request, name, user.role if user else "-", token, "new token issued")
        if until:
            write_line(
                f"{TAG_NOTE} "
                + tr(
                    "the old token works until {when}; switch n8n and scripts to the new one",
                    when=when(until),
                )
            )
        else:
            write_line(f"{TAG_NOTE} " + tr("the old token stopped working"))
        return 0

    return _run(act)


def _enable(request: CliRequest) -> int:
    def act() -> int:
        updated = _store(request).enable(str(request.option("name")))
        write_line(f"{TAG_OK} " + tr("the token of {name} works again", name=updated.name))
        return 0

    return _run(act)


def _role(request: CliRequest) -> int:
    def act() -> int:
        store = _store(request)
        before = _has_admin(store)
        updated = store.set_role(str(request.option("name")), str(request.option("role")))
        write_line(f"{TAG_OK} " + tr("{name} is now {role}", name=updated.name, role=updated.role))
        return _said_when_no_admin(store, before)

    return _run(act)


def _audit(request: CliRequest) -> int:
    chassis = _chassis(request)
    path = Path(chassis.paths.durable_dir) / AUDIT_FILE_NAME
    entries = read_audit(
        path,
        limit=int(request.option("lines", 50)),
        user=str(request.option("user") or ""),
        action=str(request.option("action") or ""),
    )
    if request.flag("as_json"):
        dump_json({"path": str(path), "entries": entries})
        return 0
    if not entries:
        write_line(f"{TAG_NOTE} " + tr("no audit records yet in {path}", path=path))
        return 0
    print_table(
        [
            [
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(entry.get("at", 0)))),
                str(entry.get("user") or "-"),
                str(entry.get("action", "-")),
                str(entry.get("command", "")) or "-",
                str(entry.get("outcome", "-")),
                str(entry.get("address", "")) or "-",
            ]
            for entry in entries
        ],
        headers=("time", "user", "action", "command", "outcome", "from"),
    )
    return 0
