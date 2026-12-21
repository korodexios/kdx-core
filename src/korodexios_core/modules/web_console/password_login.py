"""Sign in with a name and a password: the public info route and the cookie route.

``GET /api/v1/ui/sign-in`` tells the sign-in page what to offer (no secret, no user names);
``POST /api/v1/ui/password-login`` trades a name and password for the same signed HttpOnly
session cookie the sign-in link gives. A wrong name, a wrong password and a user without a
password answer alike and do the same work; repeated failures wait (``kernel/signin_limit.py``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final, cast

from ...kernel.caller_check import asleep
from ...kernel.client_origin import client_address
from ...kernel.context import CoreContext
from ...kernel.ipc import IpcRequest, IpcResponse, IpcRoute
from ...kernel.signin_limit import SignInLimiter
from ...kernel.user_passwords import check_password
from ...kernel.users import UserRecord, UserStore
from .first_account import SetupCode, code_required, first_account_routes, setup_open
from .login_link import login_routes
from .password_change import password_change_routes
from .sign_in_settings import SignInSettings, sign_in_settings
from .sign_in_shared import (
    MAX_FIELD,
    WRONG,
    audit_refusals,
    cookie_answer,
    json_only,
    request_facts,
    strict_refusal,
    throttled,
)
from .token_session import token_policy

__all__ = [
    "PASSWORD_LOGIN_PATH",
    "SIGN_IN_INFO_PATH",
    "SignInLimiter",
    "password_routes",
    "sign_in_routes",
]
ASLEEP: Final[str] = "switched off: unused too long"
ASLEEP_ERROR: Final[str] = "this account was switched off after too many days without use"
ASLEEP_HINT: Final[str] = "an admin switches it on again: kdx users enable NAME"
SIGN_IN_INFO_PATH: Final[str] = "/api/v1/ui/sign-in"
PASSWORD_LOGIN_PATH: Final[str] = "/api/v1/ui/password-login"


def _info_route(request: IpcRequest, context: CoreContext) -> dict[str, Any]:
    found = sign_in_settings(context.config, context.logs)
    facts = request_facts(request, context, found)
    users = getattr(getattr(context.chassis, "ipc", None), "users", None)
    needed = users is not None and setup_open(users)
    return {
        "methods": list(found.methods),
        "setup_needed": needed,
        "setup_needs_code": needed and code_required(context, facts),
        "secure": facts["secure"],
        "local": facts["local"],
        "public_url": found.public_url,
        "strict_refuses_http": facts["strict_refuses_http"],
    }


def _record(context: CoreContext, user: str, address: str, ok: bool) -> None:
    """Tell the bus and the audit log who tried; never the password."""
    context.bus.publish(
        "ui.sign_in", {"user": user, "address": address, "ok": ok}, source="web_console"
    )
    server = getattr(context.chassis, "ipc", None)
    if server is not None:
        outcome = "ok" if ok else "wrong name or password"
        server.audit_event("ui.sign_in", None, outcome, detail={"user": user}, address=address)


def _switched_off(context: CoreContext, users: UserStore, user: UserRecord, address: str) -> Any:
    """Refuse a right password whose token went to sleep, saying why (M4).

    A cookie would be refused on the very next request, which looked like a sign-in loop.
    """
    server = getattr(context.chassis, "ipc", None)
    days = int(getattr(server, "token_sleep_days", 0) or 0)
    if server is None or not asleep(users, user, days):
        return None
    server.audit_event("ui.sign_in", None, ASLEEP, detail={"user": user.name}, address=address)
    return 403, {"error": ASLEEP_ERROR, "hint": ASLEEP_HINT, "days": days}


def _refusal(context: CoreContext, found: SignInSettings, facts: dict[str, Any]) -> Any:
    if "password" not in found.methods:
        return 403, {"error": "password sign-in is off", "hint": "core.ui.sign_in"}
    if not token_policy(context.config)["cookie"]:
        return 403, {"error": "cookie sessions are off", "hint": "core.ipc.ui_token_cookie: true"}
    return strict_refusal(facts)


def _fields(request: IpcRequest) -> tuple[str, str, bool] | None:
    """Return (name, password, remember) from the body only, None when the request is malformed.

    The query string is never read: it reaches request logs, a body does not.
    """
    if "password" in request.query:
        return None
    body = request.payload if isinstance(request.payload, Mapping) else {}
    remember = body.get("remember", False)
    name, password = body.get("name", ""), body.get("password", "")
    if not isinstance(remember, bool):
        return None
    return (
        name.strip()[:MAX_FIELD] if isinstance(name, str) else "",
        password if isinstance(password, str) else "",
        remember,
    )


def _login_route(request: IpcRequest, limiter: SignInLimiter, context: CoreContext) -> Any:
    found = sign_in_settings(context.config, context.logs)
    facts = request_facts(request, context, found)
    refused = _refusal(context, found, facts) or json_only(request)
    if refused is not None:
        return refused
    fields = _fields(request)
    if fields is None:
        return 400, {"error": "send name, password and remember (true or false) in the JSON body"}
    name, password, remember = fields
    address = client_address(request.peer, request.headers or {}, found.trusted)
    users = getattr(getattr(context.chassis, "ipc", None), "users", None)
    known = name if users is not None and users.get(name) is not None else "?"
    wait = limiter.begin(name, address)
    if wait > 0:
        return throttled(limiter, "ui.sign_in", (known, address), wait)
    user = check_password(users, name, password[:MAX_FIELD]) if users is not None else None
    if user is None or len(password) > MAX_FIELD:
        _record(context, known, address, False)
        limiter.settle(name, address, ok=False)
        return 401, {"error": WRONG}
    limiter.settle(name, address, ok=True)
    switched_off = _switched_off(context, cast(UserStore, users), user, address)
    if switched_off is not None:
        return switched_off
    answer = cookie_answer(request, context, user, facts["secure"], remember)
    if isinstance(answer, IpcResponse):
        _record(context, user.name, address, True)
    return answer


def password_routes(
    module: str, context: Callable[[], CoreContext], limiter: SignInLimiter
) -> tuple[IpcRoute, ...]:
    """Return the sign-in info route and the password route; neither needs a token."""
    return (
        IpcRoute(
            path=SIGN_IN_INFO_PATH,
            handler=lambda request: _info_route(request, context()),
            auth=False,
            module=module,
            summary="what the sign-in page may offer ({methods, setup_needed, secure, local, "
            "...}); holds no secret and no user names",
        ),
        IpcRoute(
            path=PASSWORD_LOGIN_PATH,
            handler=lambda request: _login_route(request, limiter, context()),
            methods=("POST",),
            auth=False,
            module=module,
            summary="trade {name, password, remember} for the session cookie; 429 after "
            "repeated wrong tries",
        ),
    )


def sign_in_routes(
    module: str,
    context: Callable[[], CoreContext],
    codes: Any,
    limiter: SignInLimiter,
    setup: SetupCode,
) -> tuple[IpcRoute, ...]:
    """Return every way into the console: the link, password and first-account routes."""
    limiter.refusals.reporter = lambda report: audit_refusals(context(), report)
    return (
        *login_routes(module, context, codes),
        *first_account_routes(module, context, setup, limiter),
        *password_routes(module, context, limiter),
        *password_change_routes(module, context, limiter),
    )
