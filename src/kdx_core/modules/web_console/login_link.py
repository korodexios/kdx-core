"""One-time sign-in links: the browser signs in without ever seeing a token.

'kdx ui' and 'kdx ui link' ask the daemon for a code that works once, within 60 seconds,
and open or print '<console>#login=<code>'. The page trades the code for the HttpOnly
session cookie (``POST /api/v1/ui/login``) and drops it from the address at once, so no
token reaches an address bar, the browser history or a terminal's scrollback; a code left
there is already spent or expired. Codes live only in the daemon's memory, as SHA-256
hashes: a restart voids every code still out, and so does a new token or password of the person
it is for or of the admin who made it, or the removal of either.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from collections.abc import Callable
from typing import Any, Final

from ...kernel.caller_proof import credentials_of, in_grace
from ...kernel.client_origin import request_secure
from ...kernel.context import CoreContext
from ...kernel.ipc import IpcRequest, IpcResponse, IpcRoute
from ...kernel.ipc_wire import presented_token
from ...kernel.owner_secret import shared_base
from ...kernel.ui_session import cookie_line, cookie_name, mint, session_limits, signing_key
from ...kernel.users import OWNER_NAME
from .sign_in_settings import allows
from .token_session import cookie_seconds, token_policy

CODE_SECONDS: Final[int] = 60
MAX_PENDING: Final[int] = 256
"""Codes kept at once; the oldest goes first, so a flood cannot fill the daemon's memory."""
LOGIN_CODE_PATH: Final[str] = "/api/v1/ui/login-code"
LOGIN_PATH: Final[str] = "/api/v1/ui/login"


def _digest(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class LoginCodes:
    """Codes that sign one person in once, within CODE_SECONDS; safe across threads."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._codes: dict[str, tuple[str, float, Callable[[], bool]]] = {}

    def issue(self, name: str, holds: Callable[[], bool] = lambda: True) -> str:
        """Return a new code that signs *name* in as long as *holds* answers True."""
        code = secrets.token_urlsafe(24)
        now = self._clock()
        with self._lock:
            self._codes = {key: item for key, item in self._codes.items() if item[1] > now}
            while len(self._codes) >= MAX_PENDING:
                self._codes.pop(next(iter(self._codes)))
            self._codes[_digest(code)] = (name, now + CODE_SECONDS, holds)
        return code

    def redeem(self, code: str) -> str | None:
        """Return who *code* signs in and spend it; None when unknown, spent, expired or void."""
        with self._lock:
            found = self._codes.pop(_digest(str(code or "")), None)
        if found is None or found[1] <= self._clock() or not found[2]():
            return None
        return found[0]


def login_url(console: str, code: str) -> str:
    """Return the console address that signs in with *code* (in the fragment, never sent)."""
    return f"{console.split('#', 1)[0]}#login={code}"


def _server(context: CoreContext) -> Any:
    return getattr(context.chassis, "ipc", None)


def _standing(context: CoreContext, *names: str) -> tuple[tuple[str, str, bool], ...]:
    """Return what these people sign in with and may do; any change of it voids a code.

    The person a code is for is not enough: an admin who is removed must not keep a way in
    that they made for somebody else.
    """
    users = getattr(_server(context), "users", None)
    found = [users.get(name) if users is not None else None for name in names]
    return tuple(
        (credentials_of(user), user.role, bool(user.paths)) if user is not None else ("", "", False)
        for user in found
    )


def _code_route(request: IpcRequest, codes: LoginCodes, context: CoreContext) -> Any:
    """Issue a code for the caller, or (admin) for another user."""
    if not token_policy(context.config)["cookie"]:
        return 403, {"error": "cookie sessions are off", "hint": "core.ipc.ui_token_cookie: true"}
    if not allows(context, "link"):
        return 403, {"error": "sign-in links are off", "hint": "core.ui.sign_in"}
    caller = request.caller
    if caller is None:
        return 401, {"error": "a valid token is needed first"}
    if not presented_token(request.headers or {}):
        return 403, {"error": "a sign-in link is made with a token, not a browser session"}
    if in_grace(caller.proof):
        return 403, {"error": "this token was replaced; make the link with the new one"}
    wanted = str(request.argument("user", "") or "").strip() or caller.name
    if wanted != caller.name:
        if not caller.full_admin:
            who = f"{caller.role} limited to some paths" if caller.paths else caller.role
            return 403, {"error": f"only an admin makes a link for {wanted}; you are {who}"}
        users = getattr(_server(context), "users", None)
        if wanted != OWNER_NAME and (users is None or users.get(wanted) is None):
            return 404, {"error": f"no user named {wanted!r}"}
    before = _standing(context, wanted, caller.name)
    return {
        "code": codes.issue(wanted, lambda: _standing(context, wanted, caller.name) == before),
        "user": wanted,
        "expires_in": CODE_SECONDS,
    }


def _login_route(request: IpcRequest, codes: LoginCodes, context: CoreContext) -> Any:
    """Trade a code for the session cookie."""
    policy = token_policy(context.config)
    if not policy["cookie"]:
        return 403, {"error": "cookie sessions are off", "hint": "core.ipc.ui_token_cookie: true"}
    if not allows(context, "link"):
        return 403, {"error": "sign-in links are off", "hint": "core.ui.sign_in"}
    code = str(request.argument("code", "") or "")
    name = codes.redeem(code)
    server, limits = _server(context), session_limits(context.config)
    key = (
        signing_key(
            name or "",
            shared_base(server),
            getattr(server, "users", None),
            limits,
        )
        if name
        else ""
    )
    if not name or not key:
        return 401, {
            "error": "this sign-in link is spent or expired",
            "hint": "run 'kdx ui link' for a new one",
        }
    idle, cap, _ = limits
    seconds = cookie_seconds(policy, 0, persistent=True, idle=idle)
    value = mint(name, key, seconds, idle=idle, cap=cap)
    secure = request_secure(_server(context), request.peer, request.headers or {})
    line = cookie_line(cookie_name(request.headers or {}), value, seconds, secure=secure)
    return IpcResponse.text(
        json.dumps({"authenticated": True, "user": name}),
        content_type="application/json",
        headers=(("Set-Cookie", line),),
    )


def login_routes(
    module: str, context: Callable[[], CoreContext], codes: LoginCodes
) -> tuple[IpcRoute, ...]:
    """Return the two routes: issue a code (a token holder), and redeem one (anyone)."""
    return (
        IpcRoute(
            path=LOGIN_CODE_PATH,
            handler=lambda request: _code_route(request, codes, context()),
            methods=("POST",),
            module=module,
            role="viewer",
            summary="a one-time sign-in code for the caller ({user} for another: admin), "
            "valid 60 s; needs a token, not a browser session",
        ),
        IpcRoute(
            path=LOGIN_PATH,
            handler=lambda request: _login_route(request, codes, context()),
            methods=("POST",),
            auth=False,
            module=module,
            summary="trade a one-time sign-in code ({code}) for the session cookie",
        ),
    )
