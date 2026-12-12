"""A signed-in person changes their own password: ``POST /api/v1/ui/password``.

The body is ``{old, new}``. A wrong ``old`` counts in the same limiter as a wrong sign-in and
waits the same way. The new password changes the user's signing key, so every session of theirs
ends; the answer carries a fresh cookie for the browser that asked. The shared owner token has
no password and is refused. Neither password is read from the query, logged or recorded.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final

from ...kernel.client_origin import client_address
from ...kernel.context import CoreContext
from ...kernel.ipc import IpcRequest, IpcRoute
from ...kernel.passwords import PasswordError
from ...kernel.signin_limit import SignInLimiter
from ...kernel.user_names import UsersDamaged
from ...kernel.user_passwords import NOT_FOR_OWNER, check_password, set_password
from ...kernel.users import OWNER_NAME, UserStore
from .sign_in_settings import sign_in_settings
from .sign_in_shared import (
    MAX_FIELD,
    changed_answer,
    json_only,
    request_facts,
    strict_refusal,
    throttled,
)

__all__ = ["PASSWORD_CHANGE_PATH", "password_change_routes"]
PASSWORD_CHANGE_PATH: Final[str] = "/api/v1/ui/password"


def _fields(request: IpcRequest) -> tuple[str, str] | None:
    """Return (old, new) from the JSON body only, None when the request is malformed."""
    if "old" in request.query or "new" in request.query:
        return None
    body = request.payload if isinstance(request.payload, Mapping) else {}
    old, new = body.get("old"), body.get("new")
    return (old, new) if isinstance(old, str) and isinstance(new, str) else None


def _stored_user(request: IpcRequest, context: CoreContext) -> tuple[UserStore, str] | None:
    """Return (store, name) when the caller is a stored user, None for the owner or nobody."""
    users = getattr(getattr(context.chassis, "ipc", None), "users", None)
    caller = request.caller
    if users is None or caller is None or caller.name == OWNER_NAME:
        return None
    return (users, caller.name) if users.get(caller.name) is not None else None


def _audit(context: CoreContext, name: str, address: str, outcome: str) -> None:
    server = getattr(context.chassis, "ipc", None)
    if server is not None:
        server.audit_event("ui.password", None, outcome, detail={"user": name}, address=address)


def _change_route(request: IpcRequest, limiter: SignInLimiter, context: CoreContext) -> Any:
    found = sign_in_settings(context.config, context.logs)
    facts = request_facts(request, context, found)
    refused = strict_refusal(facts) or json_only(request)
    if refused is not None:
        return refused
    who = _stored_user(request, context)
    if who is None:
        return 403, {"error": NOT_FOR_OWNER}
    fields = _fields(request)
    if fields is None:
        return 400, {"error": "send old and new (text) in the JSON body"}
    (users, name), (old, new) = who, fields
    address = client_address(request.peer, request.headers or {}, found.trusted)
    wait = limiter.begin(name, address)
    if wait > 0:
        return throttled(context, limiter, "ui.password", (name, address), wait)
    right = check_password(users, name, old[:MAX_FIELD]) is not None and len(old) <= MAX_FIELD
    limiter.settle(name, address, ok=right)
    if not right:
        _audit(context, name, address, "wrong password")
        return 401, {"error": "wrong password"}
    try:
        set_password(users, name, new)
    except PasswordError as exc:
        return 400, {"error": str(exc)}
    except UsersDamaged as exc:  # the file stays as it is; the person reads how to repair it
        return 503, {"error": str(exc)}
    _audit(context, name, address, "ok")
    return changed_answer(request, context, name, facts["secure"])


def password_change_routes(
    module: str, context: Callable[[], CoreContext], limiter: SignInLimiter
) -> tuple[IpcRoute, ...]:
    """Return the route a signed-in user changes their own password with."""
    return (
        IpcRoute(
            path=PASSWORD_CHANGE_PATH,
            handler=lambda request: _change_route(request, limiter, context()),
            methods=("POST",),
            module=module,
            role="viewer",
            summary="change the caller's own password with {old, new}; answers with a fresh "
            "session cookie and ends their other sessions; 429 after repeated wrong tries",
        ),
    )
