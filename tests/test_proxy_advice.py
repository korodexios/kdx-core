"""A public URL with no trusted proxy makes every visitor share one throttle address.

``kdx config set`` warns when it writes either key, with the exact command that fixes it, and
``kdx doctor`` reports the same warning.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.proxy_advice import FIX_COMMAND, shares_one_address

from .test_ipc import base_args

PUBLIC = "https://console.example.org"


def _kdx(project_root: Path, capsys: pytest.CaptureFixture[str], *words: str) -> tuple[int, str]:
    code = main([*base_args(project_root), *words])
    return code, capsys.readouterr().out


@pytest.mark.parametrize(
    ("public_url", "trusted", "shared"),
    [
        (PUBLIC, [], True),
        (PUBLIC, ["  "], True),
        (PUBLIC, "127.0.0.1", True),  # not a list: the console reads it as empty
        (PUBLIC, ["127.0.0.1"], False),
        ("", [], False),
        ("  ", None, False),
    ],
)
def test_only_a_public_url_without_a_trusted_proxy_shares_one_address(
    public_url: str, trusted: object, shared: bool
) -> None:
    assert shares_one_address(public_url, trusted) is shared


def test_config_set_warns_with_the_command_that_fixes_it(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _kdx(project_root, capsys, "config", "set", "core.ui.public_url", PUBLIC)
    assert code == 0
    assert "share" in out and "throttle" in out and FIX_COMMAND in out
    code, out = _kdx(project_root, capsys, "config", "set", "core.ipc.trusted_proxies", "127.0.0.1")
    assert code == 0 and FIX_COMMAND not in out
    code, out = _kdx(project_root, capsys, "config", "set", "core.ipc.trusted_proxies", "[]")
    assert code == 0 and FIX_COMMAND in out, "emptying the list brings the warning back"


def test_config_set_of_other_keys_says_nothing_about_proxies(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _kdx(project_root, capsys, "config", "set", "core.ui.public_url", PUBLIC)[0] == 0
    code, out = _kdx(project_root, capsys, "config", "set", "core.log.level", "DEBUG")
    assert code == 0 and FIX_COMMAND not in out
    code, out = _kdx(project_root, capsys, "config", "set", "core.ui.public_url", "")
    assert code == 0 and FIX_COMMAND not in out


def test_doctor_reports_the_shared_address(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def proxy_findings() -> list[dict[str, object]]:
        code, out = _kdx(project_root, capsys, "doctor", "--json")
        assert code == 0
        checks = json.loads(out)["diagnostics"]["checks"]
        return [c for c in checks if c.get("name") == "trusted_proxies"]

    assert proxy_findings() == []
    _kdx(project_root, capsys, "config", "set", "core.ui.public_url", PUBLIC)
    found = proxy_findings()
    assert len(found) == 1 and found[0]["severity"] == "warning"
    assert FIX_COMMAND in str(found[0]["hint"]) and found[0]["module"] == "web_console"
    _kdx(project_root, capsys, "config", "set", "core.ipc.trusted_proxies", "127.0.0.1")
    assert proxy_findings() == []
