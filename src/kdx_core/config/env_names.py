"""Which environment variables carry the daemon's own secrets, under any name it reads them by.

A project may set its own prefix (``core.env.prefix``) and aliases (``core.env.aliases``), so
``MYAPP_CORE__IPC__TOKEN`` and ``LEGACY_TOKEN`` can be the daemon's token as well as
``KDX_CORE__IPC__TOKEN``. Loading a configuration declares them here; a child process then
starts without them (kernel/process_options.py). The set only grows.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping

from .loaders import normalize_env_key
from .secret_names import is_secret_key

_LOCK = threading.Lock()
_PREFIXES: set[str] = set()
_ALIASES: dict[str, str] = {}


def declare_environment(prefix: str, aliases: Mapping[str, str]) -> None:
    """Remember the prefix and the aliases a configuration reads its environment by."""
    with _LOCK:
        _PREFIXES.add(str(prefix))
        _ALIASES.update({str(name).upper(): str(key) for name, key in aliases.items()})


def is_secret_variable(name: str) -> bool:
    """Return True when *name* feeds a secret key of a configuration read in this process."""
    with _LOCK:
        prefixes, alias = sorted(_PREFIXES), _ALIASES.get(name.upper())
    keys = [alias, normalize_env_key(name, ()), *(normalize_env_key(name, p) for p in prefixes)]
    return any(key is not None and is_secret_key(key) for key in keys)


__all__ = ["declare_environment", "is_secret_variable"]
