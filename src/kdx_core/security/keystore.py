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
import contextlib
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from ..exceptions import KdxError
from ..fsio import put_in_place
from ..owner_only import private_dir, private_file

KEY_BYTES = 32
STORES = ("systemd-creds", "dpapi", "keychain", "file")
SUFFIXES = {"systemd-creds": ".cred", "dpapi": ".dpapi", "keychain": ".keychain", "file": ".key"}
RECOVERY = (
    "restore the key file from your own copy into {folder}, or start the vault over: "
    "'kdx secrets reset' and set the secrets again"
)
_TIMEOUT = 20
LOCK_SECONDS = 60.0
KEY_NAME = re.compile(r"[\w-]{1,200}")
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
    if KEY_NAME.fullmatch(name) is None:
        raise KeyStoreError(f"{name!r} is not a key name")
    for store in STORES:
        path = folder / f"{name}{SUFFIXES[store]}"
        try:
            path.stat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as exc:
            raise KeyStoreError(f"{path} cannot be read: {exc.strerror or exc}") from exc
        return MasterKey(store, path)
    return None


@contextlib.contextmanager
def creating(name: str, environ: Mapping[str, str] | None = None) -> Iterator[Path]:
    """Hold the lock under which one process at a time makes a key; yield the key folder.

    Two first runs at once would otherwise each make a key and seal with their own: whatever
    the loser sealed is lost with it.
    """
    from ..kernel.locks import NamedLock  # only here: reading a key needs no kernel

    folder = private_dir(key_dir(environ))
    with NamedLock(folder / f"{name}.lock", name="key").acquire(timeout=LOCK_SECONDS):
        yield folder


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
        with creating(name, environ) as folder:
            made = locate(name, environ)
            if made is None:
                made = _make(folder, name, choose(wanted))
            _CACHE[made.path] = made.key or _read(made, name)
            return MasterKey(made.store, made.path, _CACHE[made.path])


def _make(folder: Path, name: str, store: str) -> MasterKey:
    """Make a key in *store*, or in a file when that store refuses it."""
    key = secrets.token_bytes(KEY_BYTES)
    path = folder / f"{name}{SUFFIXES[store]}"
    try:
        _write(store, path, name, key)
    except (OSError, subprocess.SubprocessError, KeyStoreError):
        if store == "file":
            raise
        path.unlink(missing_ok=True)
        store, path = "file", folder / f"{name}{SUFFIXES['file']}"
        _write(store, path, name, key)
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


def _write(store: str, final: Path, name: str, key: bytes) -> None:
    """Put the key where *store* keeps it; its file appears whole or not at all."""
    path = final.with_name(f".{final.name}.{os.getpid()}.tmp")
    try:
        _write_to(store, path, name, base64.b64encode(key))
        put_in_place(path, final)
    finally:
        path.unlink(missing_ok=True)


def _write_to(store: str, path: Path, name: str, text: bytes) -> None:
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

        raw = unprotect(_bytes(found.path))
    else:
        raw = _bytes(found.path)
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


def _bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise KeyStoreError(
            f"the master key {path} cannot be read: {exc.strerror or exc}",
            hint="it must belong to the account the project runs as (mode 0600)",
        ) from exc
