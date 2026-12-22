"""Windows system programs are started by their full path, never by a bare name."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import kdx_core
from kdx_core.system_tools import windows_tool

SOURCE = Path(kdx_core.__file__).parent
BARE = re.compile(r"""(?<!windows_tool)[\[(]\s*["'](taskkill|icacls|schtasks)["']""")


def test_a_tool_lives_in_system32(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYSTEMROOT", r"D:\Win")
    assert windows_tool("taskkill") == r"D:\Win\System32\taskkill.exe"
    monkeypatch.delenv("SYSTEMROOT")
    monkeypatch.delenv("WINDIR", raising=False)
    assert windows_tool("icacls") == r"C:\Windows\System32\icacls.exe"


def test_no_windows_tool_is_started_by_a_bare_name() -> None:
    found = [
        f"{path.relative_to(SOURCE)}:{number}"
        for path in SOURCE.rglob("*.py")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if BARE.search(line)
    ]
    assert not found, f"a bare name would run a program from the current folder: {found}"


class _Completed:
    def __init__(self, returncode: int) -> None:
        self.returncode = returncode


def test_owner_only_acl_grants_the_current_account_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import kdx_core.system_tools as tools

    seen: list[list[str]] = []
    monkeypatch.setattr(tools.getpass, "getuser", lambda: "jana")
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")

    def run(argv: list[str], **_: object) -> _Completed:
        seen.append(argv)
        return _Completed(0)

    monkeypatch.setattr(tools.subprocess, "run", run)
    assert tools.owner_only_acl(tmp_path) is True
    assert seen == [
        [
            r"C:\Windows\System32\icacls.exe",
            str(tmp_path),
            "/inheritance:r",
            "/grant:r",
            "jana:F",
        ]
    ]


def test_owner_only_acl_reports_a_failing_tool(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import kdx_core.system_tools as tools

    monkeypatch.setattr(tools.getpass, "getuser", lambda: "jana")
    monkeypatch.setattr(tools.subprocess, "run", lambda *a, **k: _Completed(5))
    assert tools.owner_only_acl(tmp_path) is False

    def missing(*_: object, **__: object) -> _Completed:
        raise FileNotFoundError("icacls")

    monkeypatch.setattr(tools.subprocess, "run", missing)
    assert tools.owner_only_acl(tmp_path) is False


def test_owner_only_acl_without_an_account_starts_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import kdx_core.system_tools as tools

    def no_user() -> str:
        raise KeyError("no account")

    def must_not_run(*_: object, **__: object) -> _Completed:
        raise AssertionError("icacls started without an account")

    monkeypatch.setattr(tools.getpass, "getuser", no_user)
    monkeypatch.setattr(tools.subprocess, "run", must_not_run)
    assert tools.owner_only_acl(tmp_path) is False
