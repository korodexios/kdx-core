"""'kdx users grant|revoke NAME RIGHT ...': a right to read one thing of the console."""

from __future__ import annotations

from ..constants import TAG_NOTE, TAG_OK
from ..kernel.cli_contract import CliArgument, CliCommand, CliHandler, CliRequest
from ..kernel.read_grants import RIGHTS, ROUTES_OF, clean_grants
from ..kernel.token_paths import opens
from ..kernel.users import UserError, UserRecord, UserStore
from .render import tr, write_line
from .users_list import reads_the_console


def grant_commands(
    name: CliArgument, on_grant: CliHandler, on_revoke: CliHandler
) -> tuple[CliCommand, ...]:
    """Return 'kdx users grant' and 'kdx users revoke'."""
    rights = CliArgument(
        ("rights",),
        metavar="RIGHT",
        nargs="+",
        choices=RIGHTS,
        help="What to read: status, logs, metrics or config.",
    )
    return (
        CliCommand(
            name="grant",
            help="Let a user read one thing of the console beside their role.",
            handler=on_grant,
            group="core",
            args=(name, rights),
        ),
        CliCommand(
            name="revoke",
            help="Take a right to read back.",
            handler=on_revoke,
            group="core",
            args=(name, rights),
        ),
    )


def change_rights(request: CliRequest, store: UserStore, *, give: bool) -> int:
    """Give or take the named rights, and say what the user may read beside the role now."""
    name = str(request.option("name"))
    named = clean_grants(request.option("rights"))
    user = store.get(name)
    if user is None:
        raise UserError(f"no user named {name!r}")
    kept = [right for right in user.grants if right not in named]
    user = store.update(name, grants=clean_grants([*kept, *named] if give else kept))
    if user.grants:
        rights = ", ".join(user.grants)
        write_line(
            f"{TAG_OK} "
            + tr("{name} reads beside the role: {rights}", name=user.name, rights=rights)
        )
    else:
        write_line(f"{TAG_OK} " + tr("{name} reads nothing beside the role", name=user.name))
    if give:
        _say_when_useless(user, request)
    return 0


def _say_when_useless(user: UserRecord, request: CliRequest) -> None:
    """Note a right that changes nothing: the role reads it anyway, or the token cannot reach it."""
    if reads_the_console(user, request.context.config):
        write_line(f"{TAG_NOTE} " + tr("their role reads the whole console anyway"))
    for right in user.grants:
        shut = [path for path in ROUTES_OF[right] if not opens(user.paths, path)]
        if shut:
            write_line(
                f"{TAG_NOTE} " + tr("their limited token does not open {path}", path=shut[0])
            )
