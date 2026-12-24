"""'kdx docs' and the project's docs/AGENTS_GUIDE.md: named when it differs, never lost."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.cli.init_project import build_files, init_project, project_from_inputs
from kdx_core.cli.ux import UserExperience
from kdx_core.version import __version__

GUIDE = "docs/AGENTS_GUIDE.md"


@pytest.fixture()
def shop(tmp_path: Path) -> Path:
    init_project(tmp_path / "shop", project_from_inputs("pear_shop"))
    return tmp_path / "shop"


def docs(root: Path, capsys, *more: str) -> tuple[int, str]:
    code = main(["--home", str(root), "--no-log-file", "--no-color", "docs", *more])
    return code, capsys.readouterr().out


def states(out: str) -> dict[str, str]:
    return {row["path"]: row["state"] for row in json.loads(out)["documents"]}


def shipped() -> str:
    return build_files(project_from_inputs("pear_shop"))[GUIDE]


def test_a_fresh_guide_is_current_also_one_core_version_later(shop: Path, capsys) -> None:
    code, out = docs(shop, capsys, "check", "--json")
    assert code == 0 and states(out)[GUIDE] == "current"
    path = shop / GUIDE
    older = path.read_text(encoding="utf-8").replace(__version__, "0.19.0")
    path.write_text(older, encoding="utf-8")
    code, out = docs(shop, capsys, "check", "--json")
    assert code == 0 and states(out)[GUIDE] == "current"


def test_the_guide_names_the_version_of_the_core_in_its_table_only() -> None:
    """A link with the version would stay behind when the core moves on (proposal 053)."""
    lines = [line for line in shipped().split("\n") if __version__ in line]
    assert len(lines) == 1 and lines[0].startswith("| Chassis |")
    assert "`kdx guide`" in shipped()


def test_a_guide_that_differs_is_named_and_does_not_fail_the_check(shop: Path, capsys) -> None:
    path = shop / GUIDE
    old = path.read_text(encoding="utf-8").replace("KdxError", "KorodexiosError")
    path.write_text(old, encoding="utf-8")
    code, out = docs(shop, capsys, "check")
    assert code == 0, "the text may be the project's own"
    assert f"{GUIDE}: differs" in out and "kdx docs update" in out
    code, out = docs(shop, capsys, "update")  # nobody to ask
    assert code == 0 and path.read_text(encoding="utf-8") == old
    assert "-  hint" not in out and "+" in out and "delete it" in out
    path.unlink()
    code, out = docs(shop, capsys, "update", "--json")
    assert code == 0 and states(out)[GUIDE] == "written"
    assert path.read_text(encoding="utf-8") == shipped()


@pytest.mark.parametrize("answer", [True, False])
def test_update_asks_a_person_first(shop: Path, capsys, monkeypatch, answer: bool) -> None:
    path = shop / GUIDE
    path.write_text(shipped() + "\nOur own rule.\n", encoding="utf-8")
    monkeypatch.setattr(UserExperience, "is_interactive", lambda _self: True)
    monkeypatch.setattr(UserExperience, "confirm", lambda _self, _label, default: answer)
    code, out = docs(shop, capsys, "update")
    assert code == 0 and "-Our own rule." in out
    assert ("Our own rule." in path.read_text(encoding="utf-8")) is not answer


def test_a_guide_of_the_projects_own_making_is_not_ours(shop: Path, capsys) -> None:
    (shop / GUIDE).write_text("# How we work\n", encoding="utf-8")
    code, out = docs(shop, capsys, "check", "--json")
    assert code == 0 and GUIDE not in states(out)
    (shop / GUIDE).unlink()
    code, out = docs(shop, capsys, "check", "--json")
    assert code == 0 and GUIDE not in states(out)
