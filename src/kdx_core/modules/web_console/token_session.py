"""How long the console may remember its token, and the HttpOnly session cookie.

The server sets the ceiling (``core.ipc.ui_token_store`` / ``_ttl`` / ``_cookie``); the console
chooses inside it. ``GET /api/v1/ui/token-policy`` holds no secret, so the token gate can read it
before anyone has signed in. With the cookie on, ``POST /api/v1/ui/session`` trades a valid
token for an HttpOnly, SameSite=Lax cookie that no script can read and that holds a signed,
expiring session rather than the token (``kernel/ui_session.py``); the header and ``Bearer``
forms keep working in every mode.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from ...config.layered import LayeredConfig
from ...kernel.caller_proof import in_grace
from ...kernel.client_origin import request_secure
from ...kernel.context import CoreContext
from ...kernel.ipc import TOKEN_HEADER, IpcRequest, IpcResponse, IpcRoute
from ...kernel.owner_secret import shared_base
from ...kernel.ui_session import (
    cookie_line,
    cookie_name,
    grace_key,
    mint,
    session_limits,
    signing_key,
)
from ...kernel.users import Caller
from ...validate import parse_duration
from .sign_in_settings import allows

TOKEN_POLICY_PATH = "/api/v1/ui/token-policy"
SESSION_PATH = "/api/v1/ui/session"
TOKEN_STORES = ("always", "ttl", "tab", "none")
DEFAULT_TOKEN_TTL = 12 * 3600  # 'ttl' without core.ipc.ui_token_ttl


def _int(value: Any) -> int:
    """Return *value* as a non-negative int; anything else is 0."""
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def token_policy(config: LayeredConfig) -> dict[str, Any]:
    """Return how long the console may remember its token (the server sets the ceiling)."""
    store = config.get_str("core.ipc.ui_token_store", "always").strip().lower()
    if store not in TOKEN_STORES:
        store = "always"
    seconds = 0
    text = config.get_str("core.ipc.ui_token_ttl", "").strip()
    if text:
        try:
            seconds = max(0, int(parse_duration(text)))
        except ValueError:
            seconds = 0
    if store == "ttl" and not seconds:
        seconds = DEFAULT_TOKEN_TTL
    if store in ("tab", "none"):
        seconds = 0
    return {
        "token_store": store,
        "ttl_seconds": seconds,
        "cookie": config.get_bool("core.ipc.ui_token_cookie", False),
    }


def cookie_seconds(policy: dict[str, Any], wanted: int, *, persistent: bool, idle: int) -> int:
    """Return the Max-Age of a new session: the wish, within the idle window and the ceiling.

    0 keeps the cookie only until the browser closes ('tab', 'none' or a session the person
    did not want kept); the server side then lives 12 hours from the last use.
    """
    if not persistent or policy["token_store"] in ("tab", "none"):
        return 0
    seconds = min(wanted or idle, idle)
    cap = int(policy["ttl_seconds"])
    return min(seconds, cap) if cap else seconds


def _key(caller: Caller, context: CoreContext, limits: tuple[int, int, int]) -> str:
    """Return the key that signs *caller*'s session: a rotated-out token's ends with its grace."""
    server = getattr(context.chassis, "ipc", None)
    users = getattr(server, "users", None)
    if in_grace(caller.proof):
        return grace_key(caller.name, users, limits)
    return signing_key(caller.name, shared_base(server), users, limits)


def _session(request: IpcRequest, policy: dict[str, Any], context: CoreContext) -> Any:
    """Check, set or clear the session cookie that stands in for the token."""
    if not policy["cookie"]:
        return 403, {"error": "cookie sessions are off", "hint": "core.ipc.ui_token_cookie"}
    name = cookie_name(request.headers or {})
    server = getattr(context.chassis, "ipc", None)
    secure = request_secure(server, request.peer, request.headers or {})
    if request.method == "DELETE":
        return IpcResponse.text(
            json.dumps({"cleared": True}),
            content_type="application/json",
            headers=(("Set-Cookie", cookie_line(name, "", 0, secure=secure, clear=True)),),
        )
    if request.caller is None:
        return 401, {"error": "a valid token is needed first"}
    if request.method == "GET":
        return {"authenticated": True, "user": request.caller.name}
    if not allows(context, "token"):
        return 403, {"error": "signing in with a token is off", "hint": "core.ui.sign_in"}
    header = str((request.headers or {}).get(TOKEN_HEADER) or "").strip()
    if not header:
        return 400, {"error": f"send the token in the {TOKEN_HEADER} header"}
    limits = session_limits(context.config)
    idle, cap, _ = limits
    seconds = cookie_seconds(
        policy,
        _int(request.argument("seconds", 0)),
        idle=idle,
        persistent=bool(request.argument("persistent", True)),
    )
    key = _key(request.caller, context, limits)
    if not key:  # removed, or the grace ended, since the token was checked
        return 401, {"error": "a valid token is needed first"}
    value = mint(request.caller.name, key, seconds, idle=idle, cap=cap)
    return IpcResponse.text(
        json.dumps({"authenticated": True, "max_age": seconds}),
        content_type="application/json",
        headers=(("Set-Cookie", cookie_line(name, value, seconds, secure=secure)),),
    )


def token_routes(module: str, context: Callable[[], CoreContext]) -> tuple[IpcRoute, ...]:
    """Return the two routes; neither needs a token to be reached, the session checks its own."""
    return (
        IpcRoute(
            path=TOKEN_POLICY_PATH,
            handler=lambda request: token_policy(context().config),
            auth=False,
            module=module,
            summary="how long the console may remember its token "
            "({token_store, ttl_seconds, cookie}); holds no secret",
        ),
        IpcRoute(
            path=SESSION_PATH,
            handler=lambda request: _session(request, token_policy(context().config), context()),
            methods=("GET", "POST", "DELETE"),
            auth=False,
            module=module,
            summary="the browser session cookie (core.ipc.ui_token_cookie): GET checks it, "
            "POST with a valid token sets it, DELETE clears it",
        ),
    )
