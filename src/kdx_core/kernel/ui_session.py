"""The web console's session cookie: a signed, expiring stand-in for a token.

Browsers do not keep cookies apart by port, so a cookie set by the daemon on ``localhost``
travels to every other server on that host - another project's daemon, a dev server, any
local tool. The cookie therefore never holds the token itself. It holds who signed in, until
when, and an HMAC over both, keyed by the token that signed in (see below):

    v2.<name>.<started>.<expires>.<span>.<nonce>.<hex signature>

The daemon checks the signature and the expiry itself (Max-Age is only the browser's side).
A session slides: each use, at most once a day, moves its end to now + the idle window
(``core.security.level``: 30 days, strict 7; *span*, the Max-Age the person chose, when
shorter; 0 is a browser-session cookie whose server side lives 12 hours). It never passes
``core.ipc.ui_token_ttl`` counted from *started*, the sign-in.
Rotating a user's token, a new password, or a new static shared token ends every session it
signed; the owner's sessions are keyed by data/owner.key (owner_secret.py), so a restart
keeps them. The name carries
the port the browser dialled (``kdx_session_<port>``), so two daemons on one host keep their
sessions apart. Stdlib only; nothing here opens a socket.

The signing key mixes the daemon's own random secret (``data/session.key``, owner-only, a key
ring replaced on its own: ``session_keys.py``) with what the session belongs to: for a user,
the token hash and the password hash (a session made with a rotated-out token stands on that
token instead, ends with its grace and is never extended); for the owner, ``data/owner.key``
(``owner_secret.py``),
plus the token hash only when the token is static. ``users.json`` alone - a backup, a copied
data directory - mints nothing; a restart keeps every session; deleting the
file (then restarting) signs all out.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import urllib.parse
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..security.level import policy_for
from ..validate import parse_duration
from .caller_proof import credentials_of, grace_credentials, in_grace
from .client_origin import request_secure
from .ipc_wire import presented_token
from .owner_secret import shared_base
from .session_keys import ring
from .users import OWNER_NAME, Caller, UserStore, caller_of

COOKIE_PREFIX = "kdx_session"
VERSION = "v2"
SESSION_SECONDS_DEFAULT = 12 * 3600
"""How long a session lives on the server when the browser keeps it only until it closes."""
DAY = 86_400
SECRET_FILE = "session.key"
_PROCESS_SECRET = secrets.token_bytes(32)
"""Used only without a user store: such sessions end with the process."""
Limits = tuple[int, int, int]
"""(idle window, ceiling or 0, days before the signing key is replaced), see session_limits."""


def daemon_secrets(users: UserStore | None, limits: Limits | None = None) -> tuple[bytes, ...]:
    """Return the session keys kept next to users.json, newest first (session_keys.py).

    With *limits* a key past its days is replaced and one past its overlap is dropped.
    """
    if users is None:
        return (_PROCESS_SECRET,)
    idle, _, days = limits or (0, 0, 0)
    path = Path(users.path).with_name(SECRET_FILE)
    return ring(path, rotate_days=days, keep_seconds=idle + DAY if days else 0)


def cookie_name(headers: Mapping[str, str] | Any) -> str:
    """Return the cookie name for the port in the request's 'Host' header."""
    host = str(headers.get("Host") or "").strip()
    if host.startswith("["):
        port = host.split("]:", 1)[1] if "]:" in host else ""
    else:
        port = host.rsplit(":", 1)[1] if host.count(":") == 1 else ""
    return f"{COOKIE_PREFIX}_{port}" if port.isdigit() else COOKIE_PREFIX


def presented(headers: Mapping[str, str] | Any) -> str:
    """Return the session value this daemon's cookie carries, or an empty string."""
    wanted = cookie_name(headers)
    for part in str(headers.get("Cookie") or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == wanted:
            value = urllib.parse.unquote(value.strip())
            # only a signed session counts: a raw token in a cookie (the 0.9.7 form) is not read
            return value if value.startswith(f"{VERSION}.") else ""
    return ""


def credentials(headers: Mapping[str, str] | Any, cookie: bool) -> tuple[str, str]:
    """Return (token, session): a presented token, else this daemon's cookie while *cookie* is on.

    A session value counts only as the HttpOnly cookie. Sent as a token it is refused, so
    nobody holding one can mint a fresh session from it and outlive the server's ceiling.
    """
    token = presented_token(headers)
    return token, ("" if token or not cookie else presented(headers))


def _signature(key: str, fields: str) -> str:
    return hmac.new(key.encode("utf-8"), f"{VERSION}.{fields}".encode(), hashlib.sha256).hexdigest()


def _life(span: int, idle: int) -> int:
    """Return how long a session lives past its last use: the span, within the idle window."""
    return min(span or SESSION_SECONDS_DEFAULT, idle or span or SESSION_SECONDS_DEFAULT)


def _value(key: str, name: str, started: int, expires: int, span: int) -> str:
    fields = f"{name}.{started}.{expires}.{span}.{secrets.token_hex(8)}"
    return f"{VERSION}.{fields}.{_signature(key, fields)}"


def mint(name: str, key: str, span: int, *, idle: int = 0, cap: int = 0) -> str:
    """Return a session value for *name*, signed with *key*.

    *span* is the cookie's Max-Age (0: until the browser closes); *idle* the level's window
    without use; *cap* the ceiling from the sign-in (0: none).
    """
    now = int(time.time())
    expires = now + max(60, _life(int(span), int(idle)))
    if cap:
        expires = min(expires, now + max(60, int(cap)))
    return _value(key, name, now, expires, max(0, int(span)))


def _fields(value: str | None) -> tuple[str, int, int, int] | None:
    """Return (name, started, expires, span) of a well-formed value; the signature unchecked."""
    head, _, rest = str(value or "").partition(".")
    name, *tail = rest.rsplit(".", 5)  # a user name may hold dots: fixed fields from the end
    if head != VERSION or len(tail) != 5 or not name or not all(x.isdigit() for x in tail[:3]):
        return None
    return name, int(tail[0]), int(tail[1]), int(tail[2])


def session_span(value: str) -> int:
    """Return the Max-Age the session *value* was issued with (0: until the browser closes)."""
    fields = _fields(value)
    return fields[3] if fields is not None else 0


def _keys(base: str, users: UserStore | None, limits: Limits | None = None) -> list[str]:
    """Return *base* under every daemon secret, the newest first; none for an empty base."""
    if not base:
        return []
    return [
        hmac.new(secret, base.encode("utf-8"), hashlib.sha256).hexdigest()
        for secret in daemon_secrets(users, limits)
    ]


def signing_keys(
    name: str, shared: str, users: UserStore | None, limits: Limits | None = None
) -> list[str]:
    """Return the keys that verify *name*'s sessions, the signing one first.

    Each is a daemon secret over *shared* (the owner) or the user's token and password
    hashes, so a new token or password ends every session it signed, and users.json alone
    (a backup) mints nothing.
    """
    if name == OWNER_NAME:
        base = shared
    else:
        user = users.get(name) if users is not None else None
        base = credentials_of(user) if user is not None else ""
    return _keys(base, users, limits)


def signing_key(
    name: str, shared: str, users: UserStore | None, limits: Limits | None = None
) -> str:
    """Return the key that signs *name*'s new sessions now; '' for nobody."""
    keys = signing_keys(name, shared, users, limits)
    return keys[0] if keys else ""


def grace_key(name: str, users: UserStore | None, limits: Limits | None = None) -> str:
    """Return the key for a session made with *name*'s rotated-out token; '' past its grace."""
    user = users.get(name) if users is not None else None
    keys = _keys(grace_credentials(user), users, limits) if user is not None else []
    return keys[0] if keys else ""


def _signed_by(keys: list[str], signature: str, signed: str) -> bool:
    """Return True when one of *keys* made *signature*; every key is tried, right or not."""
    matches = [hmac.compare_digest(signature, _signature(key, signed)) for key in keys]
    return any(matches)


def caller_for(value: str | None, shared: str, users: UserStore | None) -> Caller | None:
    """Return who a session value belongs to, or None when it is forged, altered or expired."""
    fields = _fields(value)
    if fields is None:
        return None
    name, _, expires, _ = fields
    signed, _, signature = str(value).partition(".")[2].rpartition(".")
    if expires < time.time():
        return None
    if _signed_by(signing_keys(name, shared, users), signature, signed):
        if name == OWNER_NAME:
            return Caller(OWNER_NAME, "admin", "shared")
        user = users.get(name) if users is not None else None
        return replace(caller_of(user), proof=credentials_of(user)) if user is not None else None
    user = users.get(name) if users is not None else None
    old = grace_credentials(user) if user is not None else ""
    if user is None or not _signed_by(_keys(old, users), signature, signed):
        return None
    return replace(caller_of(user), proof=old)


def renewed(
    value: str, shared: str, users: UserStore | None, limits: Limits
) -> tuple[str, int] | None:
    """Return (new value, Max-Age) extending a valid session in use, or None when not yet due.

    *limits* is (idle window, ceiling) as session_limits returns it. A renewal is due once a
    day at most (sooner for a short window), so most answers carry no new cookie.
    """
    fields = _fields(value)
    caller = caller_for(value, shared, users)
    if fields is None or caller is None or in_grace(caller.proof):
        return None
    name, started, expires, span = fields
    idle, cap, _ = limits
    life, now = _life(span, idle), int(time.time())
    if now - (expires - life) < min(DAY, max(60, life // 7)):
        return None
    ending = min(now + life, started + cap) if cap else now + life
    key = signing_key(name, shared, users, limits)  # the newest key, replaced when due
    if ending <= expires or not key:
        return None
    return _value(key, name, started, ending, span), (ending - now if span else 0)


def with_renewal(headers: Any, renewal: tuple[tuple[str, str], ...]) -> list[tuple[str, str]]:
    """Return *headers* plus *renewal*, unless the answer sets a cookie itself (a sign-out)."""
    merged = [(str(key), str(value)) for key, value in headers]
    if any(key.lower() == "set-cookie" for key, _ in merged):
        return merged
    return merged + list(renewal)


def session_limits(config: Any) -> Limits:
    """Return (idle window, ceiling or 0, key days) for console sessions, from *config*."""
    text = config.get_str("core.ipc.ui_token_ttl", "").strip() if config is not None else ""
    try:
        cap = max(0, int(parse_duration(text))) if text else 0
    except ValueError:
        cap = 0
    store = config.get_str("core.ipc.ui_token_store", "always") if config is not None else ""
    if not cap and str(store).strip().lower() == "ttl":
        cap = SESSION_SECONDS_DEFAULT  # 'ttl' without a duration: the console's 12 hours
    policy = policy_for(config)
    return policy.session_idle, cap, policy.session_key_days


def renewal_header(
    server: Any, session: str, headers: Mapping[str, str] | Any, peer: str
) -> tuple[tuple[str, str], ...]:
    """Return the Set-Cookie that extends *session* on this answer; nothing when not due.

    Secure comes from the same decision as at sign-in (request_secure), so a session renewed
    behind an https proxy keeps the flag it was issued with.
    """
    found = renewed(
        session,
        shared_base(server),
        getattr(server, "users", None),
        server.session_limits,
    )
    if found is None:
        return ()
    secure = request_secure(server, peer, headers)
    line = cookie_line(cookie_name(headers), found[0], found[1], secure=secure)
    return (("Set-Cookie", line),)


def cookie_line(name: str, value: str, max_age: int, *, secure: bool, clear: bool = False) -> str:
    """Return the Set-Cookie value: HttpOnly, SameSite=Lax, path-wide, Secure over TLS."""
    parts = [f"{name}={urllib.parse.quote(value, safe='')}", "Path=/", "HttpOnly", "SameSite=Lax"]
    if secure:
        parts.append("Secure")
    if clear:
        parts.append("Max-Age=0")
    elif max_age > 0:
        parts.append(f"Max-Age={max_age}")
    return "; ".join(parts)
