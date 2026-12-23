"""An error on stdout is in the language of the person; stderr, logs and --json stay English."""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from kdx_core.cli import render
from kdx_core.cli.entry import main
from kdx_core.exceptions import KdxError
from kdx_core.kernel.i18n_extract import scan_source
from kdx_core.modules.backup_engine.planning import BackupError
from kdx_core.said import Said, said

WORDS = {
    "{path} is a file": "{path} je súbor",
    "give --path a folder": "zadajte do --path priečinok",
}


def slovak(text: str, /, **fields: Any) -> str:
    return WORDS.get(text, text).format(**fields) if fields else WORDS.get(text, text)


def test_a_text_remembers_how_it_was_made() -> None:
    text = said("{path} is a file", path=PurePosixPath("/x"))
    assert text == "/x is a file" and isinstance(text, Said)
    assert text.template == "{path} is a file" and text.fields == {"path": "/x"}
    assert json.dumps({"error": text}) == '{"error": "/x is a file"}'
    assert said("a {brace} stays") == "a {brace} stays"


def test_the_extractor_finds_it() -> None:
    [found] = scan_source('raise KdxError(said("{path} is a file", path=p))', "a.py")
    assert found.message == "{path} is a file"


@pytest.mark.parametrize("kind", [KdxError, BackupError])
def test_an_error_on_stdout_is_translated(
    kind: type[Exception], capsys: pytest.CaptureFixture[str]
) -> None:
    error = kind(said("{path} is a file", path="/x"), hint="give --path a folder")  # type: ignore[call-arg]
    render.set_translator(slovak)
    try:
        render.write_error(error)
    finally:
        render.set_translator(None)
    out = capsys.readouterr().out
    assert "/x je súbor" in out and "zadajte do --path priečinok" in out
    assert out.count("priečinok") == 1 and "hint" not in out
    assert "/x is a file" in str(error), "logs and --json stay English"


def test_an_ordinary_error_is_written_as_it_is(capsys: pytest.CaptureFixture[str]) -> None:
    render.write_error(ValueError("just text"))
    assert capsys.readouterr().out.strip().endswith("just text")


def test_the_texts_of_three_common_commands_are_in_the_catalogue() -> None:
    """What 'init', 'module new' and 'config set' answer to a mistake is extracted."""
    root = Path(render.__file__).parents[1]
    found: set[str] = set()
    for name in ("cli/init_project.py", "cli/scaffold.py", "config/editor.py"):
        text = (root / name).read_text(encoding="utf-8")
        found |= {item.message for item in scan_source(text, name)}
    for message in (
        "{path} is a file",
        "{name} is not a valid module name",
        "{key} is not a key the chassis or a loaded module declares",
        "name a key and a value",
        "did you mean {keys}?",
    ):
        assert message in found, message


def test_a_refused_setting_exits_as_before(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "kdx.yml").write_text("name: demo\n", encoding="utf-8")
    code = main(["--home", str(tmp_path), "config", "set", "core.log.levle", "INFO"])
    out = capsys.readouterr().out
    assert code == 2
    assert "core.log.levle is not a key" in out and "did you mean core.log.level" in out
