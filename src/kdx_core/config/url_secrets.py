"""Secrets inside a URL: the password of 'scheme://user:password@host', a token, a query value."""

from __future__ import annotations

import re
from typing import Any

from ..constants import REDACTION

_SPECIAL = re.compile(r"[:/@]")
_TOKEN = re.compile(r"[\w.~%-]{20,}")
"""'https://<token>@host': nobody has a user name this long ('ssh://git@host' stays)."""
_PORT = re.compile(r"\d{1,5}[/?#]")
_WORD = re.compile(r"\S+")
_SCHEME = frozenset("abcdefghijklmnopqrstuvwxyz0123456789+.-")
_CLOSING = {'"': '"', "'": "'", "`": "`", "<": ">"}
_MAX_URLS = 20
"""More URLs than this in one word are nobody's setting: it is masked whole, which keeps the
time in line with the length of what a caller sends."""
_QUERY = re.compile(
    r"(?i)([?&](?:access_token|auth_token|token|api_?key|key|secret|client_secret|password"
    r"|signature|sig)=)([^&#\s\"'<>]+)"
)


def _masked_word(word: str, marker: str) -> str:
    """Return *word* (no blanks in it) with the user part of each URL masked."""
    if "://" not in word or "@" not in word:
        return word
    if word.count("://") > _MAX_URLS:
        return marker
    parts: list[str] = []
    done = search = 0
    while (at := word.find("://", search)) >= 0:
        search = at + 3
        found = _secret(word, at)
        if found is not None:
            parts += [word[done : found[0]], marker]
            done = search = found[1]
    return "".join([*parts, word[done:]])


def _secret(word: str, at: int) -> tuple[int, int] | None:
    """Return where the secret of the URL whose '://' stands *at* begins and ends.

    A password goes up to the last '@', a '/' included: people paste passwords as they are. The
    quote the URL stands in ends it. 'host:8080/' is a port, unless an '@' comes before the '/'.
    """
    start = at + 3
    first = _SPECIAL.search(word, start)
    if first is None or first[0] == "/":
        return None
    if first[0] == "@":
        return (start, first.start()) if _TOKEN.fullmatch(word, start, first.start()) else None
    begin = first.end()
    left = at
    while left > 0 and word[left - 1].lower() in _SCHEME:
        left -= 1
    stop = word.find(_CLOSING.get(word[left - 1], "\n"), begin) if left else -1
    end = word.rfind("@", begin, stop if stop >= 0 else len(word))
    port = begin > start + 1 and _PORT.match(word, begin)
    near = word.find("@", begin)
    if near >= 0 and "/" not in word[begin:near]:
        end = max(end, near)
        if port:  # 'host:8080?token=a@b': the value goes on behind the '@'
            ends = (item.end() for item in _QUERY.finditer(word, begin) if item.start() < end)
            end = max(end, *ends, end)
    elif port:
        end = -1
    return (begin, end) if end > begin else None


def mask_url_credentials(value: Any, *, marker: str = REDACTION) -> Any:
    """Return *value* with what a URL in it gives away masked.

    A connection string such as 'postgres://app:hunter2@db/app' hides its secret in a
    key whose name ('database_url') says nothing about it; the shape of the value does.
    Strings, and lists of strings, are rewritten; anything else is returned unchanged.
    """
    if isinstance(value, str):
        if "://" not in value:
            return value
        value = _WORD.sub(lambda match: _masked_word(match[0], marker), value)
        return _QUERY.sub(lambda match: f"{match[1]}{marker}", value)
    if isinstance(value, list | tuple):
        return [mask_url_credentials(item, marker=marker) for item in value]
    return value


__all__ = ["mask_url_credentials"]
