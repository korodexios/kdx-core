"""Shared fixtures and the scripted module double used across the suite."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from kdx_core.config.layered import LayeredConfig
from kdx_core.kernel.cli_contract import CliCommand
from kdx_core.paths import AppPaths

_IS_POSIX = os.name != "nt"


@pytest.fixture(autouse=True)
def _private_key_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep master keys (security/keystore.py) out of the real ~/.config/kdx."""
    from kdx_core.security import keystore

    home = str(tmp_path_factory.mktemp("xdg"))
    monkeypatch.setenv("XDG_CONFIG_HOME", home)
    monkeypatch.setenv("XDG_DATA_HOME", home)  # proposals (cli/proposal_paths.py)
    monkeypatch.setenv("APPDATA", home)  # where the key lives on Windows
    # The user data dir of every OS (cli/proposal_paths.py) lies in a throwaway home, so no
    # test writes into the real ~/Library, %LOCALAPPDATA% or ~/.local/share of the runner.
    fake_home = str(tmp_path_factory.mktemp("home"))
    monkeypatch.setenv("HOME", fake_home)  # POSIX and macOS: Path.home()
    monkeypatch.setenv("USERPROFILE", fake_home)  # Windows: Path.home()
    monkeypatch.setenv("LOCALAPPDATA", str(Path(fake_home) / "AppData" / "Local"))
    keystore.forget()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip the ``posix``-marked tests on non-POSIX hosts.

    The marker alone is inert; this hook is what actually keeps POSIX-only
    behaviour (mode bits, ``os.replace`` over a live file, ``SIGUSR1``, ``/proc``)
    from running on Windows, where it would fail for reasons unrelated to the
    code under test.
    """
    skip_posix = pytest.mark.skip(reason="POSIX-only behaviour")
    for item in items:
        if "posix" in item.keywords and not _IS_POSIX:
            item.add_marker(skip_posix)


PROJECT_CONFIG = """
core:
  log:
    level: INFO
    file_enabled: false
  modules:
    autodiscover: true
    extra_paths: []
  lifecycle:
    tick_interval: 0.05
    stop_timeout: 2.0
  ipc:
    enabled: false
modules:
  scripted:
    enabled: true
"""


class ScriptedModule:
    """Contract-satisfying test double that records every lifecycle call."""

    def __init__(
        self,
        name: str = "scripted",
        *,
        fail_phase: str | None = None,
        stop_delay: float = 0.0,
        priority: int = 100,
    ) -> None:
        self.name = name
        self.description = f"Scripted module {name}."
        self.version = "0.1.0"
        self.priority = priority
        self.calls: list[str] = []
        self.commands: list[str] = []
        self.context: Any = None
        self._fail_phase = fail_phase
        self._stop_delay = stop_delay

    def init(self, context: Any) -> None:
        self.calls.append("init")
        self.context = context
        self._maybe_raise("init")

    def register_cli(self, surface: Any) -> None:
        self.calls.append("register_cli")
        self.commands.append(self.name)
        surface.add_command(
            CliCommand(name=self.name, help="Scripted command.", handler=_noop_handler)
        )

    def start(self) -> None:
        self.calls.append("start")
        self._maybe_raise("start")

    def stop(self) -> None:
        self.calls.append("stop")
        if self._stop_delay:
            import time

            time.sleep(self._stop_delay)
        self._maybe_raise("stop")

    def health(self) -> dict[str, Any]:
        return {"name": self.name, "calls": list(self.calls)}

    def _maybe_raise(self, phase: str) -> None:
        if self._fail_phase == phase:
            raise RuntimeError(f"{self.name} exploded during {phase}")


def _noop_handler(request: Any) -> int:
    return 0


@pytest.fixture()
def project_root(tmp_path: Path) -> Path:
    """Return a throwaway chassis root with a minimal kdx.yml."""
    (tmp_path / "kdx.yml").write_text(PROJECT_CONFIG, encoding="utf-8")
    return tmp_path


@pytest.fixture()
def paths(project_root: Path) -> AppPaths:
    """Return resolved paths for the throwaway project."""
    return AppPaths.discover(root=str(project_root), environ={})


@pytest.fixture()
def config(project_root: Path) -> LayeredConfig:
    """Return a layered configuration loaded from the throwaway project."""
    resolved = AppPaths.discover(root=str(project_root), environ={})
    return LayeredConfig.load(
        config_file=resolved.config_file,
        env_file=resolved.env_file,
        environ={"KDX_CORE__LOG__LEVEL": "DEBUG"},
    )


@pytest.fixture()
def scripted() -> ScriptedModule:
    """Return a fresh scripted module double."""
    return ScriptedModule()
