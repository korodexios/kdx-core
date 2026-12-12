"""'kdx users' and 'kdx audit': manage who may use the control plane, and see what they did.

Both work on files under the durable directory, so they need shell access to the host -
which is the point: whoever can run them already owns the machine. A running daemon
picks up a user change on its next request; no reload, no restart.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from ..constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ..kernel.audit import AUDIT_FILE_NAME, read_audit
from ..kernel.caller_check import asleep
from ..kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ..kernel.passwords import PasswordError
from ..kernel.user_passwords import NOT_FOR_OWNER, set_password
from ..kernel.users import OWNER_NAME, ROLES, UserError, UserStore, validate_name
from ..security.level import policy_for
from ..validate import parse_duration
from .password_prompt import ask_new_password
from .render import dump_json, print_key_values, print_table, tr, write_line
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
                args=(NAME_ARG, ROLE_OPTION, *PASSWORD_ARGS, JSON_ARG),
            ),
            _passwd_command(),
            CliCommand(
                name="remove",
                help="Delete a user; their token stops working at once.",
                handler=_remove,
                group="core",
                args=(NAME_ARG,),
            ),
            CliCommand(
                name="rotate",
                help="Issue a new token for a user; the old one keeps "
                "working for the grace period.",
                handler=_rotate,
                group="core",
                args=(NAME_ARG, GRACE_ARG, NOW_ARG, JSON_ARG),
            ),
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
            repair_command(),
        ),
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


def _when(stamp: float) -> str:
    return datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S") if stamp else "-"


def _run(action: Any) -> int:
    try:
        return int(action())
    except (UserError, PasswordError) as exc:
        write_line(f"{TAG_ERROR} {exc}")
        return int(ExitCode.ERROR)


def _list(request: CliRequest) -> int:
    def act() -> int:
        store = _store(request)
        users, seen = store.users(), store.usage.usage()
        days = policy_for(request.context.config).token_sleep_days

        def last(name: str) -> tuple[float, str]:
            usage = seen.get(name)
            return (usage.at, usage.address) if usage is not None else (0.0, "")

        def old_use(name: str) -> float:
            usage = seen.get(name)
            return usage.old_at if usage is not None else 0.0

        if request.flag("as_json"):
            dump_json(
                {
                    "users": [
                        {
                            **user.as_dict(),
                            "last_used": round(last(user.name)[0], 3),
                            "last_from": last(user.name)[1],
                            "old_last_used": round(old_use(user.name), 3),
                            "asleep": asleep(store, user, days),
                        }
                        for user in users
                    ]
                }
            )
            return 0
        if not users:
            write_line(f"{TAG_NOTE} no named users yet; the shared core.ipc.token is the owner")
            write_line(f"{TAG_NOTE} add one with: kdx users add NAME --role operator")
            return 0
        print_table(
            [
                [
                    user.name,
                    user.role,
                    _when(user.created_at),
                    _when(last(user.name)[0]),
                    last(user.name)[1] or "-",
                    "asleep" if asleep(store, user, days) else "active",
                ]
                for user in users
            ],
            headers=("name", "role", "created", "last used", "from", "state"),
        )
        for user in users:
            if user.old_until > time.time():
                write_line(
                    f"{TAG_NOTE} "
                    + tr(
                        "{name}: the old token works until {until} (last used {used})",
                        name=user.name,
                        until=_when(user.old_until),
                        used=_when(old_use(user.name)),
                    )
                )
        write_line(f"{TAG_NOTE} the shared core.ipc.token is the built-in admin 'owner'")
        return 0

    return _run(act)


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
    write_line(f"{TAG_NOTE} browser:  open http://HOST:18123/ui/ and paste the token")


def _add(request: CliRequest) -> int:
    def act() -> int:
        name = str(request.option("name"))
        role = str(request.option("role", "operator"))
        store = _store(request)
        token = store.add(name, role, _password_for_new(request, store, name))
        _show_token(request, name, role, token, f"user {name} created")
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
        if store.get(name) is None:
            raise UserError(f"no user named {name!r}")
        set_password(store, name, ask_new_password(request.flag("password_stdin")))
        write_line(
            f"{TAG_OK} " + tr("password of {name} set; their other sessions ended", name=name)
        )
        return 0

    return _run(act)


def _remove(request: CliRequest) -> int:
    def act() -> int:
        name = str(request.option("name"))
        _store(request).remove(name)
        write_line(f"{TAG_OK} " + tr("user {name} removed; their token no longer works", name=name))
        return 0

    return _run(act)


def _grace(request: CliRequest) -> float:
    """Return the old token's grace in seconds: --now, --grace, else the level's days."""
    if request.flag("now"):
        return 0.0
    text = str(request.option("grace") or "").strip()
    if not text:
        return float(policy_for(request.context.config).rotate_grace_days * 86_400)
    try:
        return max(0.0, float(parse_duration(text)))
    except ValueError as exc:
        raise UserError(f"--grace {text!r}: {exc}") from exc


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
                    when=_when(until),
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
        updated = _store(request).set_role(str(request.option("name")), str(request.option("role")))
        write_line(f"{TAG_OK} " + tr("{name} is now {role}", name=updated.name, role=updated.role))
        return 0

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
