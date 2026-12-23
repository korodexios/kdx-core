"""'kdx doctor' notes a static page of the project that no module serves."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.cli.init_project import init_project, project_from_inputs


@pytest.fixture()
def shop(tmp_path: Path) -> Path:
    root = tmp_path / "shop"
    init_project(root, project_from_inputs("pear_shop", ui="static"))
    return root


def noted(root: Path, capsys: pytest.CaptureFixture[str]) -> list[dict[str, str]]:
    capsys.readouterr()
    main(["--home", str(root), "--no-log-file", "--no-color", "doctor", "--json"])
    checks = json.loads(capsys.readouterr().out)["diagnostics"]["checks"]
    return [check for check in checks if check["name"] == "page-not-served"]


def unserve(root: Path) -> None:
    shutil.rmtree(root / "src" / "pear_shop" / "modules" / "web_app")


def test_a_seeded_page_is_served_and_says_nothing(
    shop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert noted(shop, capsys) == []


def test_a_page_without_its_module_is_noted_with_the_way_out(
    shop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unserve(shop)
    (check,) = noted(shop, capsys)
    assert check["severity"] == "info"
    assert "web/index.html" in check["message"]
    assert "kdx ui add static" in check["hint"]


def test_the_way_out_works(shop: Path, capsys: pytest.CaptureFixture[str]) -> None:
    unserve(shop)
    (shop / ".agents" / "skills" / "web-ui.md").unlink(missing_ok=True)  # older than the skill
    (shop / "web").rename(shop / "web-mine")
    assert main(["ui", "add", "static", "--path", str(shop)]) == 0
    (shop / "web-mine" / "index.html").replace(shop / "web" / "index.html")
    assert noted(shop, capsys) == []


def test_the_source_of_a_built_page_is_no_page(
    shop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unserve(shop)
    package = shop / "web" / "package.json"
    package.write_text('{"scripts": {"build": "vite build"}}', encoding="utf-8")
    assert noted(shop, capsys) == []
    package.write_text('{"scripts": {"dev": "serve"}}', encoding="utf-8")
    assert len(noted(shop, capsys)) == 1


def test_a_project_that_serves_no_files_is_left_alone(
    shop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unserve(shop)
    (shop / "kdx.local.yml").write_text("core: {ipc: {static: false}}\n", encoding="utf-8")
    assert noted(shop, capsys) == []
