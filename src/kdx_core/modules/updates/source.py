"""Where the newest version is read: a GitHub repository's latest release, or an address.

The request carries nothing about this installation: no version, no name, no id. A redirect is not
followed (kernel/outbound.py), so a token never travels to another address.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ...kernel.i18n import N_
from ...kernel.outbound import open_url
from ...version import parse_version

GITHUB_API = "https://api.github.com"
MAX_BYTES = 1024 * 1024
TIMEOUT = 10.0
_REPOSITORY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+$")
NO_SOURCE = N_("the source must be a GitHub repository (owner/name) or an http(s) address")


class SourceError(ValueError):
    """The source is not one, did not answer, or its answer names no version."""


@dataclass(frozen=True)
class Newest:
    """The newest version there is, and the page that says what is new ('' when unknown)."""

    version: str
    notes: str = ""


def _web(value: Any) -> str:
    """Return *value* when it is a plain http(s) address, else ''."""
    text = str(value or "").strip()
    parts = urllib.parse.urlsplit(text) if text.isprintable() and " " not in text else None
    return text if parts and parts.scheme in ("http", "https") and parts.hostname else ""


def address_of(source: str) -> str:
    """Return the address *source* is read from; SourceError when it is no source."""
    if _REPOSITORY.match(source):
        return f"{GITHUB_API}/repos/{source}/releases/latest"
    try:
        address = _web(source)
    except ValueError:  # a malformed IPv6 address
        address = ""
    if not address:
        raise SourceError(NO_SOURCE)
    return address


def _answer(source: str, token: str) -> Mapping[str, Any]:
    headers = {"Accept": "application/json", "User-Agent": "kdx-updates"}
    if token and _REPOSITORY.match(source):  # a private repository; nobody else gets the token
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(address_of(source), headers=headers)
    try:
        with open_url(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        with exc:
            raise SourceError(f"{source} answered HTTP {exc.code}") from exc
    except OSError as exc:
        reason = getattr(exc, "reason", None) or exc
        raise SourceError(f"{source} did not answer: {reason}") from exc
    try:
        data = json.loads(raw) if len(raw) <= MAX_BYTES else None
    except ValueError:
        data = None
    if not isinstance(data, Mapping):
        raise SourceError(f"{source} did not answer with a JSON object")
    return data


def read_newest(source: str, token: str = "") -> Newest:
    """Ask *source* for the newest version: a release's tag, or {"version", "notes"}."""
    data = _answer(source, token)
    github = _REPOSITORY.match(source) is not None
    named = str(data.get("tag_name" if github else "version") or "").strip()
    version = named.removeprefix("v")
    try:
        parse_version(version)
    except ValueError as exc:
        raise SourceError(f"{source} names no version: {named[:40]!r}") from exc
    try:
        notes = _web(data.get("html_url" if github else "notes"))
    except ValueError:
        notes = ""
    return Newest(version, notes)
