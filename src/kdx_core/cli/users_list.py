"""'kdx users list': who may use the control plane, what their token opens, when it was used."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from ..constants import TAG_NOTE
from ..kernel.caller_check import asleep
from ..kernel.cli_contract import CliRequest
from ..kernel.console_access import console_role
from ..kernel.i18n import N_
from ..kernel.token_usage import Usage
from ..kernel.users import UserRecord, UserStore, role_allows
from ..security.level import policy_for
from .render import dump_json, print_table, tr, write_line

BOTH = N_("application and console")
APPLICATION = N_("application only")


def reads_the_console(user: UserRecord, config: Any) -> bool:
    """Return whether *user* may read the console: a role that reaches it and no path limit."""
    return not user.paths and role_allows(user.role, console_role(config))


def opened_by(user: UserRecord, config: Any) -> str:
    """Return in words what *user* may open; not yet translated."""
    if user.paths:
        return ", ".join(user.paths)
    return BOTH if reads_the_console(user, config) else APPLICATION


def rights_beside(user: UserRecord, config: Any) -> list[str]:
    """Return the rights to read that the role of *user* does not already hold."""
    return [] if reads_the_console(user, config) else list(user.grants)


def when(stamp: float) -> str:
    """Return *stamp* as local time, '-' for never."""
    try:
        return datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S") if stamp else "-"
    except (OverflowError, OSError, ValueError):  # a year no calendar has
        return "-"


def _as_json(users: list[UserRecord], store: UserStore, config: Any) -> dict[str, Any]:
    seen, days = store.usage.usage(), policy_for(config).token_sleep_days
    rows = []
    for user in users:
        used = seen.get(user.name) or Usage()
        rows.append(
            {
                **user.as_dict(),
                "console": reads_the_console(user, config),
                "last_used": round(used.at, 3),
                "last_from": used.address,
                "old_last_used": round(used.old_at, 3),
                "asleep": asleep(store, user, days),
            }
        )
    return {"users": rows}


def _print(users: list[UserRecord], store: UserStore, config: Any) -> None:
    seen, days = store.usage.usage(), policy_for(config).token_sleep_days
    rows = []
    for user in users:
        used = seen.get(user.name) or Usage()
        state = "asleep" if asleep(store, user, days) else "active"
        opens = opened_by(user, config)
        words = ", ".join([opens if user.paths else tr(opens), *rights_beside(user, config)])
        times = [when(user.created_at), when(used.at), used.address or "-"]
        rows.append([user.name, user.role, words, *times, state])
    print_table(rows, headers=("name", "role", "opens", "created", "last used", "from", "state"))
    for user in users:
        if user.old_until > time.time():
            write_line(
                f"{TAG_NOTE} "
                + tr(
                    "{name}: the old token works until {until} (last used {used})",
                    name=user.name,
                    until=when(user.old_until),
                    used=when((seen.get(user.name) or Usage()).old_at),
                )
            )


def list_users(request: CliRequest, store: UserStore) -> int:
    """Print every named user, or the JSON view with --json."""
    users, config = store.users(), request.context.config
    if request.flag("as_json"):
        dump_json(_as_json(users, store, config))
        return 0
    if not users:
        write_line(f"{TAG_NOTE} no named users yet; the shared core.ipc.token is the owner")
        write_line(f"{TAG_NOTE} add one with: kdx users add NAME --role operator")
        return 0
    _print(users, store, config)
    write_line(f"{TAG_NOTE} the shared core.ipc.token is the built-in admin 'owner'")
    return 0
