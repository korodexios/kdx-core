"""The master key: made on first need, kept by the operating system's key store.

Which store keeps it, in this order: ``systemd-creds`` on Linux (the key file is sealed to
this machine and this user), DPAPI on Windows, the Keychain on macOS, else an owner-only
file. Every store leaves one file in ``~/.config/kdx`` (``%APPDATA%\\kdx`` on Windows) named
after the key: ``<name>.cred``, ``<name>.dpapi``, ``<name>.keychain`` (a marker) or
``<name>.key``. The file that exists says which store holds the key, so nothing has to be
configured and nothing about the key ever sits in the project folder.
"""

from __future__ import annotations

import base64
import os
import secrets
import shutil
import subprocess
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ..exceptions import KdxError
from ..owner_only import private_dir, private_file

KEY_BYTES = 32
STORES = ("systemd-creds", "dpapi", "keychain", "file")
SUFFIXES = {"systemd-creds": ".cred", "dpapi": ".dpapi", "keychain": ".keychain", "file": ".key"}
RECOVERY = (
    "restore the key file from your own copy into {folder}, or start the vault over: "
    "'kdx secrets reset' and set the secrets again"
)
_TIMEOUT = 20
_LOCK = threading.Lock()
_CACHE: dict[Path, bytes] = {}


class KeyStoreError(KdxError):
    """The master key exists but cannot be read, or no store could keep a new one."""


@dataclass(frozen=True)
class MasterKey:
    """The key and where it lives."""

    store: str
    path: Path
    key: bytes = b""


def project_key_name(root: str | os.PathLike[str]) -> str:
    """Return the default key name of the project at *root*: its folder name, made safe."""
    cleaned = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in Path(root).name)
    return cleaned.strip("-").lower() or "project"


def key_dir(environ: Mapping[str, str] | None = None) -> Path:
    """Return the folder that holds the key files (it is not created here)."""
    env = os.environ if environ is None else environ
    if sys.platform == "win32" and env.get("APPDATA"):  # pragma: no cover - Windows
        return Path(env["APPDATA"]) / "kdx"
    return Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kdx"


def locate(name: str, environ: Mapping[str, str] | None = None) -> MasterKey | None:
    """Return where the key *name* lives, without reading or making it."""
    folder = key_dir(environ)
    for store in STORES:
        path = folder / f"{name}{SUFFIXES[store]}"
        if path.exists():
            return MasterKey(store, path)
    return None


def choose(wanted: str = "auto") -> str:
    """Return the store a new key goes to: *wanted*, else the best this machine offers."""
    if wanted in STORES:
        return wanted
    system = sys.platform  # a plain name: mypy checks the other branches on every platform
    if system == "win32":  # pragma: no cover - Windows
        return "dpapi"
    if system == "darwin" and shutil.which("security"):  # pragma: no cover - macOS
        return "keychain"
    if shutil.which("systemd-creds") and _creds(["encrypt", "--name=kdx-probe", "-", "-"], b"x"):
        return "systemd-creds"
    return "file"


def master_key(
    name: str,
    *,
    wanted: str = "auto",
    create: bool = True,
    environ: Mapping[str, str] | None = None,
) -> MasterKey | None:
    """Return the master key *name*; make it in the best store when missing and *create*."""
    with _LOCK:
        found = locate(name, environ)
        if found is not None:
            if found.path not in _CACHE:
                _CACHE[found.path] = _read(found, name)
            return MasterKey(found.store, found.path, _CACHE[found.path])
        if not create:
            return None
        store = choose(wanted)
        path = private_dir(key_dir(environ)) / f"{name}{SUFFIXES[store]}"
        key = secrets.token_bytes(KEY_BYTES)
        try:
            _write(store, path, name, key)
        except (OSError, subprocess.SubprocessError, KeyStoreError):
            if store == "file":
                raise
            path.unlink(missing_ok=True)
            store, path = "file", path.with_suffix(SUFFIXES["file"])
            _write(store, path, name, key)
        _CACHE[path] = key
        return MasterKey(store, path, key)


def forget() -> None:
    """Drop the keys read in this process (tests; after 'kdx secrets reset')."""
    with _LOCK:
        _CACHE.clear()


def _creds(args: list[str], data: bytes) -> bytes | None:
    try:
        done = subprocess.run(
            ["systemd-creds", "--user", *args],
            input=data,
            capture_output=True,
            check=False,
            timeout=_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _keychain(*args: str) -> bytes:
    done = subprocess.run(["security", *args], capture_output=True, check=False, timeout=_TIMEOUT)
    if done.returncode != 0:
        raise KeyStoreError(f"the Keychain refused: {done.stderr.decode(errors='replace')}")
    return bytes(done.stdout)


def _write(store: str, path: Path, name: str, key: bytes) -> None:
    text = base64.b64encode(key)
    if store == "systemd-creds":
        if _creds(["encrypt", f"--name=kdx-{name}", "-", str(path)], text) is None:
            raise KeyStoreError("systemd-creds could not seal the key")
        private_file(path)
    elif store == "keychain":
        _keychain(
            "add-generic-password", "-U", "-a", "kdx", "-s", f"kdx-{name}", "-w", text.decode()
        )
        private_file(path).write_text(f"kdx-{name}\n", encoding="utf-8")
    elif store == "dpapi":  # pragma: no cover - Windows
        from .dpapi import protect

        private_file(path).write_bytes(protect(text))
    else:
        private_file(path).write_bytes(text + b"\n")


def _read(found: MasterKey, name: str) -> bytes:
    raw: bytes | None
    if found.store == "systemd-creds":
        raw = _creds(["decrypt", f"--name=kdx-{name}", str(found.path), "-"], b"")
    elif found.store == "keychain":
        raw = _keychain("find-generic-password", "-a", "kdx", "-s", f"kdx-{name}", "-w")
    elif found.store == "dpapi":  # pragma: no cover - Windows
        from .dpapi import unprotect

        raw = unprotect(found.path.read_bytes())
    else:
        raw = found.path.read_bytes()
    try:
        key = base64.b64decode((raw or b"").strip(), validate=True)
    except ValueError:
        key = b""
    if len(key) != KEY_BYTES:
        raise KeyStoreError(
            f"the master key {found.path} ({found.store}) cannot be read",
            hint=RECOVERY.format(folder=found.path.parent),
        )
    return key
