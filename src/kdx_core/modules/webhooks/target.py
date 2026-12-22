"""Where a webhook goes: one entry of modules.webhooks.targets."""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Target:
    """One outbound destination: which events, and where to."""

    pattern: str
    url: str

    @property
    def host(self) -> str:
        return urllib.parse.urlsplit(self.url).hostname or ""

    def masked(self) -> str:
        """Return the URL without its path or query, which often hold the secret."""
        parts = urllib.parse.urlsplit(self.url)
        try:
            port = f":{parts.port}" if parts.port else ""
        except ValueError:  # no number, or no port has it
            port = ":?"
        return f"{parts.scheme}://{parts.hostname or ''}{port}/..."


def parse_target(text: str) -> Target:
    """Read 'URL' or 'PATTERN URL' ('core.job.** https://n8n.example/webhook/x')."""
    parts = str(text).split()
    if not parts or len(parts) > 2:
        raise ValueError(f"a target is 'URL' or 'PATTERN URL', got {len(parts)} words")
    pattern, url = ("*", parts[0]) if len(parts) == 1 else (parts[0], parts[1])
    scheme = urllib.parse.urlsplit(url).scheme.lower()
    if scheme not in ("http", "https") or not urllib.parse.urlsplit(url).hostname:
        raise ValueError(f"target URL {Target('*', url).masked()} must be http(s):// with a host")
    if Target("*", url).masked().endswith(":?/..."):
        raise ValueError(f"target URL {Target('*', url).masked()} has a port that does not exist")
    return Target(pattern=pattern.strip(".") or "*", url=url)


__all__ = ["Target", "parse_target"]
