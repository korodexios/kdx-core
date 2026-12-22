"""Secrets inside a URL: the password of 'scheme://user:password@host', a token, a query value."""

from __future__ import annotations

import re
from typing import Any

from ..constants import REDACTION

_PASSWORD = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/\s:@]*):(?!\d{1,5}[/?#])([^\s\"'<>]+)@")
"""Up to the last '@', a '/' included: people paste passwords as they are. ':8080/' is a port."""
_TOKEN = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([\w.~%-]{20,})@")
"""'https://<token>@host': nobody has a user name this long ('ssh://git@host' stays)."""
_QUERY = re.compile(
    r"(?i)([?&](?:access_token|auth_token|token|api_?key|key|secret|client_secret|password"
    r"|signature|sig)=)([^&#\s\"'<>]+)"
)


def mask_url_credentials(value: Any, *, marker: str = REDACTION) -> Any:
    """Return *value* with what a URL in it gives away masked.

    A connection string such as 'postgres://app:hunter2@db/app' hides its secret in a
    key whose name ('database_url') says nothing about it; the shape of the value does.
    Strings, and lists of strings, are rewritten; anything else is returned unchanged.
    """
    if isinstance(value, str):
        if "://" not in value:
            return value
        value = _PASSWORD.sub(lambda match: f"{match[1]}{match[2]}:{marker}@", value)
        value = _TOKEN.sub(lambda match: f"{match[1]}{marker}@", value)
        return _QUERY.sub(lambda match: f"{match[1]}{marker}", value)
    if isinstance(value, list | tuple):
        return [mask_url_credentials(item, marker=marker) for item in value]
    return value


__all__ = ["mask_url_credentials"]
