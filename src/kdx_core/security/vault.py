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
import contextlib
import json
import secrets
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import jsonio
from ..exceptions import KdxError
from ..fsio import atomic_write_text
from .keystore import KEY_NAME, KeyStoreError, master_key, project_key_name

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

RESET_HINT = "start over with 'kdx secrets reset' and set the secrets again"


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
            data = jsonio.load_path(self.path)
        except (OSError, ValueError) as exc:
            raise VaultError(f"{self.path} cannot be read: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
            raise VaultError(f"{self.path} is not a kdx vault")
        if not isinstance(data.get("key"), str) or KEY_NAME.fullmatch(data["key"]) is None:
            raise VaultError(f"{self.path} names no master key", hint=RESET_HINT)
        return data

    def key_name(self) -> str:
        """Return the name of the master key this vault opens with."""
        return str(self._document()["key"])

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
        opened, closed = self.readable()
        if closed:
            raise self._shut(closed)
        return opened

    def readable(self) -> tuple[dict[str, Any], list[str]]:
        """Return the values that open, and the keys of those that do not."""
        if not self.path.exists():
            return {}, []
        document = self._document()
        entries = document["entries"]
        if not entries:
            return {}, []
        cipher = self._cipher(document["key"], create=False)
        opened: dict[str, Any] = {}
        for key, sealed in entries.items():
            with contextlib.suppress(ValueError):  # InvalidTag too, see _open
                opened[key] = _open(cipher, key, sealed)
        return opened, sorted(set(entries) - set(opened))

    def _shut(self, closed: list[str]) -> VaultError:
        name = self.key_name()
        return VaultError(
            f"{', '.join(closed)} in {self.path.name} does not open with the key '{name}'",
            hint=MOVED_HINT.format(name=name),
        )

    def put(self, items: Mapping[str, Any]) -> None:
        """Seal *items* (dotted key -> value) into the vault, replacing older values.

        Refused while an entry that stays does not open: a new master key would lock it out for
        good, and a vault under two keys opens with neither.
        """
        if not items:
            return
        document = self._document()
        staying = set(document["entries"]) - set(items)
        if staying and (closed := sorted(staying & set(self.readable()[1]))):
            raise self._shut(closed)
        cipher = self._cipher(document["key"], create=not staying)
        for key, value in items.items():
            document["entries"][str(key)] = _sealed(cipher, str(key), value)
        self._save(document)

    def move(self, old: str, new: str) -> None:
        """Seal the value of *old* again under *new*: an entry opens only under its own name."""
        document = self._document()
        entries = document["entries"]
        if new in entries:
            raise VaultError(f"{new} is sealed already", hint=f"kdx config unset {new}")
        if old not in entries:
            raise VaultError(f"{old} is not sealed", hint="'kdx secrets list' shows the names")
        cipher = self._cipher(document["key"], create=False)
        try:
            entries[new] = _sealed(cipher, new, _open(cipher, old, entries[old]))
        except ValueError as exc:
            raise self._shut([old]) from exc
        del entries[old]
        self._save(document)

    def rekey(self, name: str) -> None:
        """Seal every value again under the master key *name*, made when it is missing."""
        opened = self.values()  # before a key is made: a vault that does not open changes nothing
        cipher = self._cipher(name, create=True)
        entries = {key: _sealed(cipher, key, value) for key, value in opened.items()}
        self._save({**self._document(), "key": name, "entries": entries})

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
        atomic_write_text(self.path, json.dumps(document, indent=1, sort_keys=True), private=True)


def _sealed(cipher: AESGCM, key: str, value: Any) -> str:
    """Return *value* sealed under *key*."""
    nonce = secrets.token_bytes(NONCE_BYTES)
    return base64.b64encode(
        nonce + cipher.encrypt(nonce, json.dumps(value).encode(), key.encode())
    ).decode()


def _open(cipher: AESGCM, key: str, sealed: object) -> Any:
    """Return the value sealed under *key*; ValueError when it does not open."""
    from cryptography.exceptions import InvalidTag

    blob = base64.b64decode(str(sealed), validate=True)
    try:
        return json.loads(cipher.decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], key.encode()))
    except InvalidTag as exc:
        raise ValueError(f"{key} does not open") from exc


def sealed_layer(
    local_values: Mapping[str, Any], beside: Path | None
) -> tuple[dict[str, Any], str]:
    """Return the local layer with the vault's values on top, and what went wrong if anything.

    The vault sits next to *beside* (the local layer, else the config file). A vault that
    does not open never stops the program: those keys stay unset and the problem is returned
    for 'kdx doctor' to explain.
    """
    merged = dict(local_values)
    vault_file = beside.parent / VAULT_NAME if beside is not None else None
    if vault_file is None or not vault_file.exists():
        return merged, ""
    vault = Vault(vault_file)
    try:
        opened, closed = vault.readable()
        merged.update(opened)
        if closed:
            raise vault._shut(closed)
    except VaultError as exc:
        return merged, f"{exc.message}. {exc.hint or ''}".strip()
    return merged, ""


def note_problem(config: Any, logger: Any) -> None:
    """Log once per start that sealed values are missing: without them webhooks go unsigned."""
    if problem := sealed_layer({}, config.local_config_file or config.config_file)[1]:
        logger.error(f"sealed settings are missing, their keys read as unset: {problem}")
