"""Secrets inside queued task payloads, sealed at rest at ``strict``.

A value under a secret key (``is_secret_key``: ``token``, ``password``, ``api_key`` ...) is
stored in the queue file as ``{"kdx-sealed": "<base64>"}`` - AES-256-GCM under the master key,
the key name bound as associated data - and opened again only when a worker claims the task,
so its handler sees the real value. Listings (``kdx queue``, the console) show the sealed
form, never the secret.
"""

from __future__ import annotations

import base64
import secrets
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..config.secret_names import is_secret_key
from .keystore import KeyStoreError, master_key, project_key_name
from .level import policy_for
from .vault import VAULT_NAME, Vault, VaultError

MARK = "kdx-sealed"
NONCE_BYTES = 12
SEEN_TASKS = 1_000_000


class QueueSealer:
    """Seal and open the secret values of one project's queue payloads."""

    def __init__(self, key_name: str, vault_file: Path | None = None, queue: Any = None) -> None:
        self._name = key_name
        self._queue = queue
        self._vault_file = vault_file

    def _cipher(self, *, create: bool = False) -> Any:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        found = master_key(self._name, create=False)
        if found is None and create and not self._vault_waits() and not self._tasks_wait():
            found = master_key(self._name, create=True)
        if found is None:  # a new key would open nothing and hide that the old one is lost
            raise KeyStoreError(
                f"there is no master key {self._name!r} on this machine",
                hint="docs/SECURITY.md 'Moving to another machine' brings it back",
            )
        return AESGCM(found.key)

    def _vault_waits(self) -> bool:
        """Return True while the vault holds secrets of this key: a new one would hide the old."""
        if self._vault_file is None or not self._vault_file.exists():
            return False
        vault = Vault(self._vault_file)
        try:
            return vault.key_name() == self._name and bool(vault.sealed_keys())
        except VaultError:
            return True

    def _tasks_wait(self) -> bool:
        """Return True while a task sealed under the missing key waits in the queue."""
        if self._queue is None:
            return False
        waiting = [*self._queue.tasks(state="queued", limit=SEEN_TASKS)]
        waiting += self._queue.tasks(state="running", limit=SEEN_TASKS)
        return any(_sealed(task.payload) for task in waiting)

    def seal(self, value: Any, key: str = "") -> Any:
        """Return *value* with every secret-keyed leaf replaced by its sealed form."""
        if isinstance(value, dict):
            return {
                name: self._leaf(name, item) if is_secret_key(name) else self.seal(item, name)
                for name, item in value.items()
            }
        if isinstance(value, list):
            return [self.seal(item, key) for item in value]
        return value

    def _leaf(self, name: str, item: Any) -> Any:
        if item is None or (isinstance(item, dict) and MARK in item):
            return item
        import json

        nonce = secrets.token_bytes(NONCE_BYTES)
        sealed = self._cipher(create=True).encrypt(
            nonce, json.dumps(item, default=str).encode(), str(name).encode()
        )
        return {MARK: base64.b64encode(nonce + sealed).decode()}

    def open(self, value: Any) -> Any:
        """Return *value* with every sealed leaf opened again."""
        import json

        if isinstance(value, dict):
            if set(value) == {MARK}:
                return value
            opened: dict[str, Any] = {}
            for name, item in value.items():
                if isinstance(item, dict) and set(item) == {MARK}:
                    blob = base64.b64decode(str(item[MARK]))
                    plain = self._cipher().decrypt(
                        blob[:NONCE_BYTES], blob[NONCE_BYTES:], str(name).encode()
                    )
                    opened[name] = json.loads(plain)
                else:
                    opened[name] = self.open(item)
            return opened
        if isinstance(value, list):
            return [self.open(item) for item in value]
        return value

    def opened(self, task: Any) -> Any:
        """Return the claimed *task* with its payload opened for the handler."""
        return replace(task, payload=self.open(task.payload)) if task is not None else None


def _sealed(value: Any) -> bool:
    """Return True when a leaf of *value* is sealed."""
    if isinstance(value, dict):
        return MARK in value or any(_sealed(item) for item in value.values())
    return isinstance(value, list) and any(_sealed(item) for item in value)


def queue_sealer(config: Any, paths: Any, queue: Any = None) -> QueueSealer | None:
    """Return the sealer the level asks for (strict), else None."""
    if not policy_for(config).seal_queue:
        return None
    beside = paths.local_config_file or paths.config_file or paths.root / VAULT_NAME
    return QueueSealer(project_key_name(paths.root), Path(beside).with_name(VAULT_NAME), queue)
