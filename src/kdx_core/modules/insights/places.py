"""The settings of the statistics: where sums may go, which groups of them, to whom to write.

Every place and the group about security is off until a person turns it on. A place without an
address is not offered at all.
"""

from __future__ import annotations

import platform
import urllib.parse
from collections.abc import Mapping
from typing import Any, Final

from ...config.schema import ConfigField, ConfigKind, ConfigSchema
from ...kernel.i18n import N_
from ...kernel.insights_wire import MAX_MESSAGE, SCHEMA
from ...kernel.project import project_identity
from ...security.level import policy_for
from ...version import __version__
from .sharing import GROUPS, web_address

CORE_ISSUES: Final[str] = "korodexios/kdx-core"
SWITCHES: Final[tuple[str, ...]] = ("author", "own", *GROUPS)
"""What ``kdx insights share`` turns on and off: two places and four groups."""


def _switch(name: str, on: bool, label: str, description: str) -> ConfigField:
    key = f"to_{name}" if name in ("author", "own") else f"with_{name}"
    return ConfigField(key, kind=ConfigKind.BOOL, default=on, label=label, description=description)


_FIELDS: Final[tuple[ConfigField, ...]] = (
    ConfigField(
        "level",
        default="off",
        label="Statistics of use",
        description="off, basic (how commands end), full (and how long they take) or "
        "debug (single steps too, for a limited time).",
    ),
    ConfigField(
        "debug_for",
        default="1h",
        label="Length of a debug record",
        description="How long the level debug records steps, 24h at most.",
    ),
    _switch(
        "author", False, N_("Send to the author"), N_("Weekly sums go to the application's author.")
    ),
    _switch("own", False, N_("Send to my own address"), N_("Weekly sums go to own_address.")),
    _switch("use", True, N_("Use"), N_("How often things are used.")),
    _switch("speed", True, N_("Speed"), N_("How long things take.")),
    _switch("reliability", True, N_("Reliability"), N_("How things end.")),
    _switch("security", False, N_("Security"), N_("Whether https and sealed secrets are used.")),
    ConfigField(
        "own_address",
        default="",
        label="My own address",
        description="Where your own receiver of the sums listens (insights_receiver).",
    ),
    ConfigField(
        "author_address",
        default="",
        label="Address of the author",
        description="Where the application's author receives sums and messages.",
    ),
    ConfigField(
        "app",
        default="",
        label="Name of the application",
        description="The name the application's sums are sent under; its author sets it.",
    ),
    ConfigField(
        "issues",
        default="",
        label="Repository for suggestions",
        description="GitHub repository (owner/name) where suggestions are written.",
    ),
)


def schema(module: str) -> ConfigSchema:
    """Return every setting of the module."""
    return ConfigSchema(module=module, fields=_FIELDS)


def switch_key(what: str) -> str:
    """Return the setting *what* of ``SWITCHES`` turns on and off."""
    return f"to_{what}" if what in ("author", "own") else f"with_{what}"


def places(config: Any) -> list[dict[str, Any]]:
    """Return the places that have an address, each with whether it is switched on."""
    found = []
    for name in ("author", "own"):
        address = web_address(config.get_str(f"{name}_address", ""))
        if address:
            on = config.get_bool(switch_key(name), False)
            found.append({"id": name, "address": address, "on": on})
    return found


def groups(config: Any) -> dict[str, bool]:
    """Return which groups of the sums may be sent."""
    return {name: config.get_bool(switch_key(name), name != "security") for name in GROUPS}


def security_facts(config: Any) -> dict[str, bool]:
    """Return the yes/no answers about security; nothing that names this installation."""
    public = config.get_str("core.ui.public_url", "")
    return {
        "https": config.get_bool("core.ipc.tls", False) or public.startswith("https://"),
        "sealed_secrets": bool(policy_for(config).seal_secrets),
        "console_for_admins": config.get_str("core.ui.console_role", "") == "admin",
    }


def writers(config: Any) -> list[dict[str, str]]:
    """Return to whom a person can write: the application's author and the core's."""
    found = []
    issues, address = (
        config.get_str("issues", "").strip(),
        web_address(config.get_str("author_address", "")),
    )
    if address:
        found.append({"id": "app", "address": address})
    elif issues.count("/") == 1 and issues.replace("/", "").replace("-", "").isascii():
        found.append({"id": "app", "issues": issues})
    found.append({"id": "core", "issues": CORE_ISSUES})
    return found


def technical(context: Any) -> dict[str, str]:
    """Return what may stand beside a message when the person ticks it: versions and the system."""
    identity = project_identity(context.config, context.paths.root)
    return {
        "application": str(identity.version),
        "kdx-core": __version__,
        "python": platform.python_version(),
        "system": platform.system(),
    }


def message_of(context: Any, config: Any, said: Mapping[str, Any]) -> dict[str, Any]:
    """Return what a message would be: its ``body`` as sent, and for GitHub the ``url``.

    ValueError when there is no text, it is too long, or nobody to send it to.
    """
    text = str(said.get("text") or "").strip()
    if not 0 < len(text) <= MAX_MESSAGE:
        raise ValueError(f"write a text of 1-{MAX_MESSAGE} characters")
    chosen = [item for item in writers(config) if item["id"] == said.get("to", "core")]
    if not chosen:
        raise ValueError("this application names nobody to write to")
    kind = "problem" if said.get("kind") == "problem" else "idea"
    facts = technical(context) if said.get("technical") is True else {}
    to = chosen[0]
    if "issues" in to:
        lines = [text, *(["", "---"] if facts else []), *(f"{k}: {v}" for k, v in facts.items())]
        first = " ".join(text.splitlines()[0].split())[:80]
        query = urllib.parse.urlencode({"title": first, "body": "\n".join(lines)})
        return {"to": to, "body": "\n".join(lines), "url": issue_url(to["issues"], query)}
    body: dict[str, Any] = {
        "schema": SCHEMA,
        "app": config.get_str("app", ""),
        "message": {"kind": kind, "text": text},
    }
    if facts:
        body["message"]["technical"] = facts
    return {"to": to, "body": body}


def issue_url(repository: str, query: str) -> str:
    """Return the page of GitHub where a person sends the text under their own account."""
    return f"https://github.com/{repository}/issues/new?{query}"


__all__ = ["SWITCHES", "groups", "message_of", "places", "schema", "security_facts", "writers"]
