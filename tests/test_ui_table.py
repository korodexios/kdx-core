"""Small charts in a table cell, sorting by a header, and the settings bar: the declared part."""

from __future__ import annotations

import pytest

from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.modules.web_console.front import STATIC_DIR


@pytest.mark.parametrize("kind", ["bar", "dots"])
def test_a_column_may_be_a_small_chart(kind: str) -> None:
    columns = [{"key": "seconds", "label": "Seconds", "kind": kind}]
    panel = {"id": "runs", "type": "table", "source": "/api/v1/bench/runs", "columns": columns}
    manifest = build_manifest([("bench", {"panels": [panel]})])
    assert manifest["issues"] == []
    assert manifest["modules"][0]["panels"][0]["columns"][0]["kind"] == kind


@pytest.mark.parametrize("name", ["shell-table.js", "shell-config.js"])
def test_the_page_loads_the_parts_before_the_shell(name: str) -> None:
    page = (STATIC_DIR / "shell.html").read_text("utf-8")
    assert page.index(name) < page.index('src="shell.js"')


def test_a_sealed_value_is_never_written_into_the_list_of_changes() -> None:
    script = (STATIC_DIR / "shell-config.js").read_text("utf-8")
    line = script[script.index("function words(") :].splitlines()[1]
    assert "item.secret || item.sealed" in line
    assert "•••" in line
