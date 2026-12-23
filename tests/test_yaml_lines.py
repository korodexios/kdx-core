"""A changed setting leaves the comments of kdx.local.yml where a person wrote them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from kdx_core.cli.entry import main
from kdx_core.config.editor import EditPlan, write_local

from .test_ipc import base_args

FILE = """\
# my machine
core:
  log:
    level: INFO  # quiet at night
  ui:
    # the wall display
    frame: two
    sign_in: [password, link]
modules:
  demo:
    # three is enough
    limit: 3
    tags:
      - a
      - b
# modules.shop: later
"""


def change(path: Path, sets: dict[str, Any], *unsets: str) -> str:
    write_local(path, EditPlan(sets, unsets, {}))
    return path.read_text(encoding="utf-8")


@pytest.fixture
def local(tmp_path: Path) -> Path:
    path = tmp_path / "kdx.local.yml"
    path.write_text(FILE, encoding="utf-8")
    return path


def test_only_the_line_of_the_setting_changes(local: Path) -> None:
    assert change(local, {"core.log.level": "DEBUG"}) == FILE.replace("INFO", "DEBUG")
    now = FILE.replace("INFO", "DEBUG").replace("[password, link]", "[token]")
    assert change(local, {"core.ui.sign_in": ["token"]}) == now


def test_a_new_setting_joins_its_table(local: Path) -> None:
    text = change(local, {"core.log.json": True, "core.ui.home": "/app/", "app.name": "Shop: one"})
    assert "    level: INFO  # quiet at night\n    json: true\n" in text
    assert "    sign_in: [password, link]\n    home: /app/\nmodules:\n" in text
    assert text.count("#") == FILE.count("#")
    assert yaml.safe_load(text)["app"] == {"name": "Shop: one"}


def test_a_removed_setting_takes_its_line_and_the_table_it_empties(local: Path) -> None:
    text = change(local, {}, "core.log.level", "modules.demo.tags")
    assert "log:" not in text and "tags" not in text and "# three is enough" in text
    assert yaml.safe_load(text) == {
        "core": {"ui": {"frame": "two", "sign_in": ["password", "link"]}},
        "modules": {"demo": {"limit": 3}},
    }


def test_a_list_over_several_lines_is_replaced(local: Path) -> None:
    text = change(local, {"modules.demo.tags": ["c"]})
    assert "# three is enough" in text and "# modules.shop: later" in text
    assert yaml.safe_load(text)["modules"]["demo"] == {"limit": 3, "tags": ["c"]}


@pytest.mark.parametrize("value", ["a: b # c", "", "on", "1", 'say "hi"', "two\nlines", None, 1.5])
def test_every_value_comes_back_as_it_was(local: Path, value: Any) -> None:
    text = change(local, {"core.log.level": value, "x.y": value})
    loaded = yaml.safe_load(text)
    assert loaded["core"]["log"]["level"] == value and loaded["x"]["y"] == value
    assert "# quiet at night" in text and "# modules.shop: later" in text


@pytest.mark.parametrize(
    "text",
    [
        "core.log.level: INFO\n",
        "core: {log: {level: INFO}}\n",
        "core:\n  log.level: INFO\n",
        "core:\n",
        "base: &b {level: INFO}\ncore:\n  log: *b\n",
        "core:\n  log:\n    level: INFO",
        "core:\n  log: INFO\n",
        "core:\n  log:\n    level: |\n      INFO\n\n  name: x\n",
        "# nothing yet\n",
        "",
    ],
)
def test_every_other_shape_still_says_what_was_asked(tmp_path: Path, text: str) -> None:
    path = tmp_path / "kdx.local.yml"
    path.write_text(text, encoding="utf-8")
    assert yaml.safe_load(change(path, {"core.log.level": "DEBUG"}))["core"]["log"] == {
        "level": "DEBUG"
    }
    assert "level" not in change(path, {}, "core.log.level")


def test_the_command_says_when_comments_had_to_go(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = project_root / "kdx.local.yml"
    argv = [*base_args(project_root), "config", "set", "core.log.level", "DEBUG"]
    path.write_text("core: {log: {level: INFO}}  # mine\n", encoding="utf-8")
    assert main(argv) == 0
    assert "comments" in capsys.readouterr().out
    path.write_text("core:\n  log:\n    level: INFO  # mine\n", encoding="utf-8")
    assert main([*argv, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["comments_lost"] is False
    assert path.read_text(encoding="utf-8") == "core:\n  log:\n    level: DEBUG  # mine\n"
