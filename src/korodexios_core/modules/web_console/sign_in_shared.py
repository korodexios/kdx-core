"""What the password routes share: where a request comes from, the cookie answer, the 429."""

from __future__ import annotations

import json
from typing import Any, Final

from ...kernel.client_origin import is_local, request_secure
from ...kernel.context import CoreContext
from ...kernel.ipc import IpcRequest, IpcResponse
from ...kernel.owner_secret import shared_base
from ...kernel.signin_limit import SignInLimiter
from ...kernel.signin_refusals import RefusalReport
from ...kernel.ui_session import (
    cookie_line,
    cookie_name,
    credentials,
    mint,
    session_limits,
    session_span,
    signing_key,
)
from ...kernel.users import UserRecord
from ...security.level import configured_level
from .sign_in_settings import SignInSettings
from .token_session import cookie_seconds, token_policy

MAX_FIELD: Final[int] = 1024
WRONG: Final[str] = "wrong name or password"
THROTTLED: Final[str] = "too many wrong tries"


def request_facts(
    request: IpcRequest, context: CoreContext, found: SignInSettings
) -> dict[str, Any]:
    """Return where this request comes from: local, secure, and whether strict refuses it."""
    return transport_facts(request.peer, request.headers or {}, context, found)


def transport_facts(
    peer: str, headers: Any, context: CoreContext, found: SignInSettings
) -> dict[str, Any]:
    """Return the facts of request_facts from the peer and the headers alone."""
    local = is_local(peer, headers, proxied=found.proxied)
    secure = request_secure(getattr(context.chassis, "ipc", None), peer, headers)
    strict = configured_level(context.config) == "strict"
    return {
        "local": local,
        "secure": secure,
        "strict_refuses_http": strict and not secure and not local,
    }


def strict_refusal(facts: dict[str, Any]) -> Any:
    """Return the 403 answer when the strict level refuses this plain-http request, else None."""
    if facts["strict_refuses_http"]:
        return 403, {
            "error": "strict security level: sign in over https only",
            "hint": "serve the console over TLS ('kdx tls init', then 'kdx run --tls') "
            "or behind a proxy listed in core.ipc.trusted_proxies",
        }
    return None


def json_only(request: IpcRequest) -> Any:
    """Return the 415 answer unless the body comes as application/json (a charset may follow).

    A browser sends text/plain, a form or no type across sites without asking first; a JSON
    type makes it ask (a CORS preflight), which no foreign origin is granted. These routes
    trust the peer's address or a cookie, so they never read a body that did not ask.
    """
    kind = ""
    for key, value in (request.headers or {}).items():
        if str(key).lower() == "content-type":
            kind = str(value)
    if kind.split(";", 1)[0].strip().lower() == "application/json":
        return None
    return 415, {"error": "send the body as JSON with Content-Type: application/json"}


def throttled(limiter: SignInLimiter, route: str, who: tuple[str, str], wait: int) -> IpcResponse:
    """Return the 429 for *route* and count it for the audit log (``kernel/signin_refusals``).

    *who* is (the user name, or "?" for an unknown one; the client address).
    """
    limiter.refusals.refused(route, *who)
    return too_many_tries(wait)


def audit_refusals(context: CoreContext, report: RefusalReport) -> None:
    """Write one summary of refused attempts: the total, and who was refused how often."""
    server = getattr(context.chassis, "ipc", None)
    if server is not None:
        detail, address = report.detail(), report.address()
        server.audit_event(report.route, None, THROTTLED, detail=detail, address=address)


def too_many_tries(wait: int) -> IpcResponse:
    """Return the 429 answer that tells the client to wait *wait* seconds."""
    return IpcResponse.text(
        json.dumps({"error": THROTTLED, "retry_after": wait}),
        status=429,
        content_type="application/json",
        headers=(("Retry-After", str(wait)),),
    )


def session_cookie(
    request: IpcRequest, context: CoreContext, user: str, secure: bool, remember: bool
) -> str:
    """Return the Set-Cookie line of a new session for *user*; '' when sessions are off."""
    limits, policy = session_limits(context.config), token_policy(context.config)
    server = getattr(context.chassis, "ipc", None)
    skey = signing_key(user, shared_base(server), getattr(server, "users", None), limits)
    if not policy["cookie"] or not skey:
        return ""
    idle, cap, _ = limits
    seconds = cookie_seconds(policy, 0, persistent=remember, idle=idle)
    value = mint(user, skey, seconds, idle=idle, cap=cap)
    return cookie_line(cookie_name(request.headers or {}), value, seconds, secure=secure)


def cookie_answer(
    request: IpcRequest, context: CoreContext, user: UserRecord, secure: bool, remember: bool
) -> Any:
    """Answer a sign-in with a session cookie for *user*, whose password was just verified.

    The key is derived from the stored hashes, so a password changed after the check would
    sign this cookie under the new key: the answer is then a refusal, never a session.
    """
    line = session_cookie(request, context, user.name, secure, remember)
    if not line:
        return 403, {"error": "cookie sessions are off", "hint": "core.ipc.ui_token_cookie: true"}
    users = getattr(getattr(context.chassis, "ipc", None), "users", None)
    now = users.get(user.name) if users is not None else None
    if now is None or now.password_hash != user.password_hash:
        return 401, {"error": WRONG}
    return IpcResponse.text(
        json.dumps({"authenticated": True, "user": user.name}),
        content_type="application/json",
        headers=(("Set-Cookie", line),),
    )


def changed_answer(request: IpcRequest, context: CoreContext, user: str, secure: bool) -> Any:
    """Answer a finished password change: a fresh cookie only for a caller who held a session.

    The new password ended every session of *user*; a browser that asked with its session
    cookie gets a new one (as persistent as the old), a token caller gets none. Never an error:
    the password is already changed.
    """
    headers = request.headers or {}
    policy = token_policy(context.config)
    _, session = credentials(headers, bool(policy["cookie"]))
    line = ""
    if session:
        line = session_cookie(request, context, user, secure, session_span(session) > 0)
    return IpcResponse.text(
        json.dumps({"changed": True}),
        content_type="application/json",
        headers=(("Set-Cookie", line),) if line else (),
    )
