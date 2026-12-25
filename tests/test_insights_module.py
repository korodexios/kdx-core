"""The built-in module 'insights': off until asked, then sums of commands and declared events."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core import Chassis
from kdx_core.cli.entry import main

from .test_console_role import fetch, port_of
from .test_console_token import TOKEN, build

SHELF = """
from kdx_core import Module


class Shelf(Module):
    name = "shelf"
    description = "exports lists"
    version = "0.1.0"


MODULE = Shelf
"""
MANIFEST = """[module]
name = "shelf"
version = "0.1.0"
entrypoint = "module.MODULE"

[events.export]
text = "A list was exported"
words = { format = ["pdf", "csv"] }

[events.broken]
words = { format = "pdf" }
"""


@pytest.fixture
def root(project_root: Path) -> Path:
    package = project_root / "modules" / "shelf"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("from . import module\n", encoding="utf-8")
    (package / "module.py").write_text(SHELF, encoding="utf-8")
    (package / "kdx_module.toml").write_text(MANIFEST, encoding="utf-8")
    return project_root


@pytest.fixture
def started(root: Path) -> Iterator[Any]:
    made: list[Chassis] = []

    def start(level: str = "") -> Chassis:
        extra = {"modules.insights.level": level} if level else {}
        made.append(build(root, **{"core.modules.extra_paths": [str(root / "modules")], **extra}))
        return made[-1]

    yield start
    for chassis in made:
        chassis.shutdown()


def rows(chassis: Chassis) -> list[dict[str, Any]]:
    module: Any = chassis.registry.get("insights").module  # type: ignore[union-attr]
    return module.rows()


def finish(chassis: Chassis, command: str) -> None:
    job = chassis.submit_job(command)
    until = time.monotonic() + 10
    while chassis.jobs.get(job["id"]).state == "running":  # type: ignore[union-attr]
        assert time.monotonic() < until
        time.sleep(0.02)


def test_nothing_is_counted_until_somebody_turns_it_on(started: Any, root: Path) -> None:
    chassis = started()
    chassis.context.scope("shelf").count("export", format="pdf")
    finish(chassis, "updates show")
    assert rows(chassis) == []
    assert not list(root.rglob("insights/*.json"))


def test_basic_counts_how_commands_end_and_full_adds_the_time(started: Any) -> None:
    chassis = started("basic")
    finish(chassis, "updates show")
    (row,) = [row for row in rows(chassis) if row["module"] == "commands"]
    assert (row["event"], row["ended"], row["median"]) == ("updates.show", {"done": 1}, None)
    chassis.shutdown()
    full = started("full")
    finish(full, "updates show")
    (row,) = [row for row in rows(full) if row["module"] == "commands"]
    assert row["count"] == 2 and row["median"] is not None  # the first one was kept by the stop


def test_a_module_counts_what_its_manifest_declares(started: Any) -> None:
    chassis = started("full")
    scope = chassis.context.scope("shelf")
    scope.count("export", seconds=0.2, format="pdf")
    scope.count("export", format="/home/jana/a.pdf")  # not a listed word: dropped, never raised
    scope.count("import")
    scope.count("broken")
    (row,) = [row for row in rows(chassis) if row["module"] == "shelf"]
    assert (row["event"], row["words"], row["count"]) == ("export", {"format": "pdf"}, 1)
    assert "jana" not in json.dumps(rows(chassis))


def test_the_route_tells_the_sums_with_the_sentence_of_the_event(started: Any) -> None:
    chassis = started("full")
    chassis.context.scope("shelf").count("export", format="pdf")
    status, body, _ = fetch(port_of(chassis), "GET", "/api/v1/insights", TOKEN)
    assert status == 200 and body["level"] == "full"
    assert [row["text"] for row in body["rows"]] == ["A list was exported"]


def test_the_sums_lie_where_git_does_not_look(started: Any, root: Path) -> None:
    started("full").shutdown()
    assert [path.relative_to(root).parts[0] for path in root.rglob("insights/*.json")] == ["var"]


def test_on_and_off_in_a_terminal(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def run(*words: str) -> tuple[int, str]:
        code = main(["--home", str(root), "--no-log-file", "--no-color", "insights", *words])
        return code, capsys.readouterr().out

    assert "off" in run("show")[1]
    assert run("on")[0] == 0
    assert json.loads(run("show", "--json")[1])["level"] == "basic"
    assert run("on", "full")[0] == 0
    assert json.loads(run("show", "--json")[1])["level"] == "full"
    assert run("on", "everything")[0] != 0
    assert run("off")[0] == 0
    view = json.loads(run("show", "--json")[1])
    assert (view["level"], view["rows"]) == ("off", [])


def test_off_deletes_what_was_counted(started: Any, root: Path) -> None:
    chassis = started("full")
    chassis.context.scope("shelf").count("export", format="pdf")
    chassis.shutdown()
    assert list(root.rglob("insights/*.json"))
    main(["--home", str(root), "--no-log-file", "insights", "off"])
    assert not list(root.rglob("insights/*.json"))


def test_a_terminal_beside_the_daemon_shows_what_it_counts_now(
    started: Any, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chassis = started("full")
    chassis.context.scope("shelf").count("export", format="pdf")
    module: Any = chassis.registry.get("insights").module
    kept, module._counts = module._counts, None  # one process plays both: the terminal has no sums
    answer = {"level": "full", "rows": [{"event": "from-the-daemon"}], "sentences": []}
    module.view, before = lambda: answer, module.view
    try:
        assert module.live()["rows"] == answer["rows"]
    finally:
        module.view, module._counts = before, kept
