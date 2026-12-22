"""The secret vault: config secrets encrypted beside kdx.local.yml, in ``kdx.local.vault``.

At ``standard`` and ``strict`` a key ``is_secret_key`` names (a token, a password, a key a
module declared ``secret=True``) is written here instead of in clear text. Each value is
sealed on its own with AES-256-GCM under the master key (:mod:`.keystore`); its key name is
the associated data, so a value moved to another key does not open. The configuration reads
the vault as part of the local layer, so modules see their value as before and need no
change. The file holds no key: a copy of the project, a backup or a git accident leaks
nothing without the master key, which stays in ``~/.config/kdx`` or the OS key store.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..exceptions import KdxError
from ..owner_only import private_file
from .keystore import KeyStoreError, master_key, project_key_name

if TYPE_CHECKING:  # pragma: no cover - typing only; loaded on first use to keep startup fast
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VAULT_NAME = "kdx.local.vault"
SCHEMA = 1
NONCE_BYTES = 12
MOVED_HINT = (
    "the vault opens only with its master key '{name}'. On a new machine copy "
    "~/.config/kdx/{name}.key from the old one (a .cred key cannot move: on the old "
    "machine run 'kdx secrets unseal' first), or start over with 'kdx secrets reset' "
    "and set the secrets again"
)


class VaultError(KdxError):
    """The vault cannot be read or written."""


class Vault:
    """One vault file; values are decrypted only when asked for."""

    def __init__(
        self, path: Path, *, wanted: str = "auto", environ: Mapping[str, str] | None = None
    ) -> None:
        self.path = Path(path)
        self._wanted = wanted
        self._environ = environ

    def _document(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema": SCHEMA, "key": project_key_name(self.path.parent), "entries": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise VaultError(f"{self.path} cannot be read: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
            raise VaultError(f"{self.path} is not a kdx vault")
        return data

    def key_name(self) -> str:
        """Return the name of the master key this vault opens with."""
        return str(self._document().get("key") or project_key_name(self.path.parent))

    def sealed_keys(self) -> list[str]:
        """Return the sealed key names; no decryption."""
        return sorted(self._document()["entries"]) if self.path.exists() else []

    def _cipher(self, name: str, *, create: bool) -> AESGCM:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        try:
            found = master_key(name, wanted=self._wanted, create=create, environ=self._environ)
        except KeyStoreError as exc:
            raise VaultError(exc.message, hint=MOVED_HINT.format(name=name)) from exc
        if found is None:
            raise VaultError(
                f"the master key '{name}' of {self.path.name} is missing",
                hint=MOVED_HINT.format(name=name),
            )
        return AESGCM(found.key)

    def values(self) -> dict[str, Any]:
        """Return every sealed value, decrypted; VaultError when any does not open."""
        if not self.path.exists():
            return {}
        document = self._document()
        entries = dict(document["entries"])
        if not entries:
            return {}
        from cryptography.exceptions import InvalidTag

        name = str(document.get("key"))
        cipher = self._cipher(name, create=False)
        opened: dict[str, Any] = {}
        for key, sealed in entries.items():
            try:
                blob = base64.b64decode(str(sealed), validate=True)
                plain = cipher.decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], key.encode())
            except (ValueError, InvalidTag) as exc:
                raise VaultError(
                    f"{key} in {self.path.name} does not open with the key '{name}'",
                    hint=MOVED_HINT.format(name=name),
                ) from exc
            opened[key] = json.loads(plain)
        return opened

    def put(self, items: Mapping[str, Any]) -> None:
        """Seal *items* (dotted key -> value) into the vault, replacing older values."""
        if not items:
            return
        document = self._document()
        cipher = self._cipher(str(document["key"]), create=True)
        for key, value in items.items():
            nonce = secrets.token_bytes(NONCE_BYTES)
            sealed = cipher.encrypt(nonce, json.dumps(value).encode(), str(key).encode())
            document["entries"][str(key)] = base64.b64encode(nonce + sealed).decode()
        self._save(document)

    def remove(self, keys: Iterable[str]) -> list[str]:
        """Drop *keys*; return the ones that were there. The file goes once it is empty."""
        if not self.path.exists():
            return []
        document = self._document()
        gone = [key for key in keys if document["entries"].pop(key, None) is not None]
        if gone and not document["entries"]:
            self.path.unlink()
        elif gone:
            self._save(document)
        return gone

    def _save(self, document: dict[str, Any]) -> None:
        temporary = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        private_file(temporary).write_text(
            json.dumps(document, indent=1, sort_keys=True), encoding="utf-8"
        )
        os.replace(temporary, self.path)


def sealed_layer(
    local_values: Mapping[str, Any], beside: Path | None
) -> tuple[dict[str, Any], str]:
    """Return the local layer with the vault's values on top, and what went wrong if anything.

    The vault sits next to *beside* (the local layer, else the config file). A vault that
    does not open never stops the program: its keys stay unset and the problem is returned
    for 'kdx doctor' to explain.
    """
    merged = dict(local_values)
    vault_file = beside.parent / VAULT_NAME if beside is not None else None
    if vault_file is None or not vault_file.exists():
        return merged, ""
    try:
        merged.update(Vault(vault_file).values())
    except VaultError as exc:
        return merged, f"{exc.message}. {exc.hint}"
    return merged, ""
