"""Which configuration keys are secret: by their name, or because a module said so."""

from __future__ import annotations

import threading
from collections.abc import Iterable

from ..constants import KEY_SEPARATOR, SECRET_KEY_COMPOUNDS, SECRET_KEY_SEGMENTS, SECRET_KEY_WORDS

_DECLARED_SECRETS: set[str] = set()
_DECLARED_LOCK = threading.Lock()


def declare_secret_keys(keys: Iterable[str]) -> None:
    """Mark *keys* (full dotted names) as sensitive, whatever their names look like.

    A module says ``ConfigField("targets", secret=True)`` when the value is a secret its
    name does not betray - a webhook URL, a connection string. The registry declares the
    full key here when it collects the schema, so 'kdx config show', the web console,
    and the audit mask it like any 'token' or 'password'. The set only grows: a key
    once known to be secret stays masked for the life of the process.
    """
    cleaned = {str(key).strip().lower() for key in keys if str(key).strip()}
    if cleaned:
        with _DECLARED_LOCK:
            _DECLARED_SECRETS.update(cleaned)


def declared_secret_keys() -> frozenset[str]:
    """Return every key a schema declared sensitive in this process."""
    with _DECLARED_LOCK:
        return frozenset(_DECLARED_SECRETS)


def is_secret_key(key: str) -> bool:
    """Return True when *key* names a value that should not be printed in clear.

    A key is sensitive when any of its dot-separated segments names a secret
    (token, password, api_key, ...). Matching runs on whole segments, on the
    snake_case words inside a segment, and on two-word compounds, so
    'core.ipc.auth' stays readable while 'core.ipc.token', 'modules.x.api_key'
    and 'modules.backup.aws_access_key_id' are all masked. A key a module schema
    declared ``secret=True`` is sensitive too (see :func:`declare_secret_keys`).
    """
    lowered = str(key).strip().lower()
    declared = declared_secret_keys()
    if lowered in declared or any(lowered.startswith(f"{name}.") for name in declared):
        return True
    segments = [part.strip() for part in lowered.split(KEY_SEPARATOR) if part.strip()]
    for segment in segments:
        if segment in SECRET_KEY_SEGMENTS:
            return True
        words = [word for word in segment.split("_") if word]
        if any(word in SECRET_KEY_WORDS for word in words):
            return True
        joined = f"_{'_'.join(words)}_"
        if any(marker in joined for marker in SECRET_KEY_COMPOUNDS):
            return True
    return False


__all__ = ["declare_secret_keys", "declared_secret_keys", "is_secret_key"]
