"""Two ways into the local settings: 'kdx locale set' beside 'config set', and odd YAML values."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
import yaml

from kdx_core import yamlio
from kdx_core.cli.entry import main
from kdx_core.config.url_secrets import mask_url_credentials
from kdx_core.paths import AppPaths
from kdx_core.security.sealing import editing


def kdx(root: Path, *args: str) -> int:
    return main(["--home", str(root), "--no-log-file", "--no-color", *args])


def test_locale_set_waits_for_another_change(project_root: Path) -> None:
    local = project_root / "kdx.local.yml"
    codes: list[int] = []
    setting = threading.Thread(
        target=lambda: codes.append(kdx(project_root, "locale", "set", "sk"))
    )
    with editing(AppPaths.discover(project_root)):
        setting.start()
        setting.join(1.5)
        assert setting.is_alive() and not local.exists()
        local.write_text("core: {cli: {width: 123}}\n", encoding="utf-8")
    setting.join(20)
    assert codes == [0]
    saved = yaml.safe_load(local.read_text(encoding="utf-8"))
    assert saved == {"core": {"cli": {"width": 123}, "locale": "sk"}}


def test_a_date_that_does_not_exist_is_a_configuration_error(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(yaml.YAMLError):
        yamlio.safe_load("day: 2024-13-45")
    (project_root / "kdx.yml").write_text("app: {day: 2024-13-45}\n", encoding="utf-8")
    assert kdx(project_root, "status") == 3
    assert "unexpected" not in "".join(capsys.readouterr())


@pytest.mark.parametrize(
    ("url", "shown"),
    [
        ("postgres://app:hun/ter@db/app", "postgres://app:#@db/app"),
        ("postgres://app:hun@ter@db/app", "postgres://app:#@db/app"),
        ("see http://127.0.0.1:8080/a@b now", "see http://127.0.0.1:8080/a@b now"),
        ("ssh://git@host/x and mail a@b", "ssh://git@host/x and mail a@b"),
    ],
)
def test_a_password_pasted_into_a_url_is_masked_whole(url: str, shown: str) -> None:
    assert mask_url_credentials(url, marker="#") == shown
