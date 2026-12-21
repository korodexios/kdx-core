"""A token that opens only some paths: 'kdx users add NAME --only /api/v1/shop/agent/'.

A program on another machine needs one drop-box, not the whole control plane. A user record may
therefore list path prefixes; such a user's token (and any session of theirs) opens those paths
and what lies below them, plus ``/health``. Everything else answers 403 before the route's own
role is looked at: the status, the event feeds, rpc, MCP and the page files alike. An empty list
is no limit. A prefix ends at a path segment: '/api/v1/shop' never opens '/api/v1/shopping'.
"""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Iterable
from typing import Any, Final

from .ipc_paths import HEALTH_PATH
from .user_names import UserError

MAX_PATHS: Final[int] = 32
MAX_LENGTH: Final[int] = 200
_PLAIN: Final[re.Pattern[str]] = re.compile(r"^(?:/[A-Za-z0-9._~-]+)+$")


def clean_paths(items: Any) -> tuple[str, ...]:
    """Return *items* as path prefixes without a trailing slash; UserError for a bad one.

    Only plain paths are taken, so a limit always means what it says: no query, no escape
    ('%2e'), no '..', no wildcard, and not '/' alone, which would limit nothing.
    """
    if not isinstance(items, list | tuple):
        raise UserError("the paths of a limited token must be a list of paths")
    cleaned: list[str] = []
    for item in items:
        text = str(item).strip().rstrip("/") if isinstance(item, str) else ""
        dotted = any(part in (".", "..") for part in text.split("/"))
        if not _PLAIN.match(text) or dotted or len(text) > MAX_LENGTH:
            raise UserError(
                f"path {str(item)[:MAX_LENGTH]!r} is not a plain path below '/', "
                "for example /api/v1/shop/agent/"
            )
        cleaned.append(text)
    if len(cleaned) > MAX_PATHS:
        raise UserError(f"at most {MAX_PATHS} paths per user")
    return tuple(dict.fromkeys(cleaned))


def opens(paths: Iterable[str], target: str) -> bool:
    """Return True when a token limited to *paths* (empty: not limited) may ask for *target*.

    *target* is the request line's path as sent. It is unescaped the way a static mount reads
    it; one that climbs ('..'), doubles a slash or holds a backslash is never inside a limit.
    """
    limits = tuple(paths)
    if not limits:
        return True
    path = urllib.parse.unquote(str(target).split("?", 1)[0])
    trimmed = path.rstrip("/")
    if trimmed == HEALTH_PATH:
        return True
    odd = "\\" in path or "//" in path or any(part in (".", "..") for part in path.split("/"))
    return not odd and any(
        trimmed == prefix or trimmed.startswith(prefix + "/") for prefix in limits
    )
