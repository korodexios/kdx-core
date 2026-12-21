"""The Users screen: an admin adds people, sets passwords and changes roles in the browser.

The screen is a table (``GET /api/v1/ui/users``), a row action per change and a form to add
someone, all declared in this module's ``[ui]`` and run through the ordinary command route as
``kdx ui users add|passwd|role|remove``; each needs the admin role. The terminal twins are
``kdx users ...``. A password is a named value of the request body (``password``), never part of
the argument list: ``--password`` is a ``body_only`` argument, so a value typed on a command line
is refused and help does not offer it; it is not echoed, and the audit log masks it.

Guard rails: nobody removes themselves, the last named admin stays an admin, and the shared
owner token is never a row. A new person gets no token printed (the browser would keep it in a
job's output); they sign in with the password, and ``kdx users rotate`` issues a token later.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final

from ...cli.render import tr, write_line
from ...cli.users_list import opened_by
from ...constants import TAG_ERROR, TAG_OK, ExitCode
from ...kernel.cli_contract import BODY_ONLY, CliArgument, CliCommand, CliRequest
from ...kernel.context import CoreContext
from ...kernel.i18n import N_
from ...kernel.ipc import IpcRoute
from ...kernel.passwords import PasswordError
from ...kernel.user_names import LastAdmin
from ...kernel.user_passwords import set_password
from ...kernel.users import (
    ROLES,
    UserError,
    UserStore,
    control_plane_request,
    role_allows,
    validate_name,
)
from .sign_in_settings import sign_in_settings
from .sign_in_shared import transport_facts

__all__ = ["USERS_PATH", "users_command", "users_routes", "visible_to"]
USERS_PATH: Final[str] = "/api/v1/ui/users"
_NAME = CliArgument(("name",), metavar="NAME", help="User name (a-z, 0-9, '.', '_', '-').")
_TERMINAL = N_(
    "the console form sends this password; in a terminal use 'kdx users add NAME --password' "
    "or 'kdx users passwd NAME' (scripts: --password-stdin)"
)
_PASSWORD = CliArgument(("--password",), dest="password", action=BODY_ONLY, help=_TERMINAL)


def _store(request: CliRequest) -> UserStore:
    chassis = request.options.get("chassis") or request.context.chassis
    store = getattr(chassis, "users", None)
    if store is None:  # pragma: no cover - the chassis always attaches one
        raise UserError("this chassis has no user store")
    if request.caller is not None and request.caller.paths:
        raise UserError(tr("a limited token manages no people"))
    return store  # type: ignore[no-any-return]


def _last_admin(name: str) -> str:
    return tr("{name} is the last admin; make another admin first", name=name)


def _existing(store: UserStore, name: str) -> Any:
    user = store.get(name)
    if user is None:
        raise UserError(tr("there is no user named {name}", name=name))
    return user


def _over_the_wire(request: CliRequest) -> None:
    """Refuse a password sent from afar over plain http at the strict level, as sign-in does."""
    origin, context = control_plane_request(), request.context
    if origin is None:  # a terminal on this machine
        return
    found = sign_in_settings(context.config, context.logs)
    if transport_facts(*origin, context, found)["strict_refuses_http"]:
        raise UserError(
            tr(
                "strict security level: a password is sent over https only; serve the console "
                "over TLS ('kdx tls init', then 'kdx run --tls') or behind a proxy listed in "
                "core.ipc.trusted_proxies"
            )
        )


def _from_the_form(request: CliRequest) -> None:
    """Refuse a terminal run: only the console form's request body carries the password (M8)."""
    if not request.options.get("rpc"):
        raise UserError(tr(_TERMINAL))


def _attempt(action: Callable[[], str]) -> int:
    try:
        write_line(f"{TAG_OK} {action()}")
    except (UserError, PasswordError) as exc:
        write_line(f"{TAG_ERROR} {exc}")
        return int(ExitCode.ERROR)
    return int(ExitCode.SUCCESS)


def _add(request: CliRequest) -> int:
    def act() -> str:
        _from_the_form(request)
        name = validate_name(request.option("name"))
        role = str(request.option("role") or "viewer")
        password = str(request.option("password") or "")
        if not password:
            raise UserError(tr("a new person needs a password: they sign in with it"))
        _over_the_wire(request)
        _store(request).add(name, role, password)  # the token is dropped, never shown
        return tr(
            "{name} added as {role}; they can sign in with the password", name=name, role=role
        )

    return _attempt(act)


def _passwd(request: CliRequest) -> int:
    def act() -> str:
        _from_the_form(request)
        name = str(request.option("name"))
        store = _store(request)
        if _existing(store, name).paths:
            raise UserError(tr("the token of {name} is limited; it takes no password", name=name))
        _over_the_wire(request)
        set_password(store, name, str(request.option("password") or ""))
        return tr("password of {name} set; their other sessions ended", name=name)

    return _attempt(act)


def _role(request: CliRequest) -> int:
    def act() -> str:
        name, role = str(request.option("name")), str(request.option("role"))
        store = _store(request)
        _existing(store, name)
        try:
            store.set_role(name, role, keep_admin=True)  # checked inside the store's lock
        except LastAdmin:
            raise UserError(_last_admin(name)) from None
        return tr("{name} is now {role}", name=name, role=role)

    return _attempt(act)


def _remove(request: CliRequest) -> int:
    def act() -> str:
        name = str(request.option("name"))
        store = _store(request)
        if request.caller is not None and request.caller.name == name:
            raise UserError(tr("you cannot remove yourself; ask another admin"))
        _existing(store, name)
        try:
            store.remove(name, keep_admin=True)  # checked inside the store's lock
        except LastAdmin:
            raise UserError(_last_admin(name)) from None
        return tr("user {name} removed; their token no longer works", name=name)

    return _attempt(act)


def _writing_commands(module: str) -> tuple[CliCommand, ...]:
    role_option = CliArgument(("--role",), choices=ROLES, default="viewer", help="Role [viewer].")
    return (
        CliCommand(
            name="add",
            help="Add a person with a password.",
            handler=_add,
            args=(_NAME, role_option, _PASSWORD),
            module_name=module,
            role="admin",
        ),
        CliCommand(
            name="passwd",
            help="Set a person's password.",
            handler=_passwd,
            args=(_NAME, _PASSWORD),
            module_name=module,
            role="admin",
        ),
    )


def users_command(module: str) -> CliCommand:
    """Return 'ui users', the admin-only commands the Users screen runs."""
    role_argument = CliArgument(("role",), metavar="ROLE", choices=ROLES, help="Role.")
    return CliCommand(
        name="users",
        help="Add people and change their password or role (admin; the Users screen).",
        module_name=module,
        role="admin",
        subcommands=(
            *_writing_commands(module),
            CliCommand(
                name="role",
                help="Change a person's role.",
                handler=_role,
                args=(_NAME, role_argument),
                module_name=module,
                role="admin",
            ),
            CliCommand(
                name="remove",
                help="Remove a person; their token stops working.",
                handler=_remove,
                args=(_NAME,),
                module_name=module,
                role="admin",
            ),
        ),
    )


def _rows(context: CoreContext) -> list[dict[str, Any]]:
    store = getattr(context.chassis, "users", None)
    if store is None:  # pragma: no cover - the chassis always attaches one
        return []
    seen = store.usage.usage()
    rows = []
    for user in store.users():
        used = seen.get(user.name)
        stamp = round(used.at, 3) if used and used.at else None
        word = "set" if user.password_hash else "not set"
        opens = opened_by(user, context.config)  # the page translates the two sentences
        rows.append({**user.as_dict(), "password": word, "opens": opens, "last_used": stamp})
    return rows


def users_routes(module: str, context: Callable[[], CoreContext]) -> tuple[IpcRoute, ...]:
    """Return the admin-only list the Users screen shows (no hash, no token, no owner row)."""
    return (
        IpcRoute(
            path=USERS_PATH,
            handler=lambda request: {"users": _rows(context())},
            module=module,
            role="admin",
            summary="the named users with role and whether a password is set; admin only",
        ),
    )


def visible_to(manifest: Mapping[str, Any], role: str | None) -> dict[str, Any]:
    """Return *manifest* without the panels that ask for a higher role than *role*.

    A panel may say ``role = "admin"``; an area left with no panel disappears. *role* None (a
    terminal on the daemon's own machine) sees everything. The routes and commands still check
    the role themselves: this only keeps a screen out of sight of someone who cannot use it.
    """
    if role is None:
        return dict(manifest)
    modules = []
    for entry in manifest["modules"]:
        panels = [p for p in entry["panels"] if role_allows(role, str(p.get("role") or "viewer"))]
        if panels or entry.get("sections"):
            modules.append({**entry, "panels": panels})
    return {**manifest, "modules": modules}
