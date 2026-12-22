"""What a command sent over the control plane may name: files, languages and numbers."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.cli_contract import CliArgument, CliCommand
from kdx_core.kernel.users import UserStore

from .test_console_role import port_of, rpc
from .test_console_token import build


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    yield built
    built.shutdown()


def run(chassis: Chassis, role: str, command: str, *argv: str) -> tuple[int, Any, str]:
    """Return (HTTP status, exit code, output or error) of 'kdx *command* *argv*' over rpc."""
    assert isinstance(chassis.users, UserStore) and port_of(chassis)
    if chassis.users.get(role) is not None:
        chassis.users.remove(role)
    token = chassis.users.add(role, role)
    status, data = rpc(chassis, token, command, args={"argv": list(argv)})
    result = data.get("result") or {}
    return status, result.get("exit_code"), str(result.get("output") or data.get("error"))


@pytest.mark.parametrize("language", ["../../../../out", "/out", "en/../../../out", "sk\n", "."])
def test_a_wiki_page_stays_in_its_wiki(chassis: Chassis, project_root: Path, language: str) -> None:
    before = sorted(project_root.parent.rglob("*.md"))
    status, code, text = run(
        chassis, "operator", "wiki new", "page", "--title", "T", "--lang", language
    )
    assert (status, code) == (200, 2) and "language code" in text
    assert sorted(project_root.parent.rglob("*.md")) == before


def test_a_required_secret_may_come_in_the_body(chassis: Chassis) -> None:
    """A page keeps a secret out of the tokens: they and the body together are the call."""
    command = CliCommand(
        name="connect",
        help="Connect.",
        args=(
            CliArgument(("name",)),
            CliArgument(("--password",), dest="password", required=True),
            CliArgument(("--level",), dest="level", type="int", required=True),
        ),
        handler=lambda _request: 0,
    )
    tokens = {"argv": ["pear", "--level", "3"]}
    made = chassis._rpc_namespace(command, {**tokens, "password": "tree"})
    assert (made.name, made.password, made.level) == ("pear", "tree", 3)
    made = chassis._rpc_namespace(command, {"name": "pear", "password": "tree", "level": 3})
    assert (made.name, made.password, made.level) == ("pear", "tree", 3)
    for missing in ({}, {"password": None}, {"password": []}):
        with pytest.raises(LookupError):
            chassis._rpc_namespace(command, {**tokens, **missing})


def test_a_wiki_page_in_a_language_still_works(chassis: Chassis, project_root: Path) -> None:
    for language in ("sk", "pt_BR"):
        done = run(chassis, "operator", "wiki new", "page", "--title", "T", "--lang", language)
        assert done[:2] == (200, 0)
        assert (project_root / "docs" / "wiki" / f"page.{language}.md").is_file()


@pytest.mark.parametrize(
    ("command", "argv"),
    [
        ("queue show", ["9" * 30]),
        ("queue list", ["--limit", "9" * 30]),
        ("queue submit", ["mail", "--max-attempts", "9" * 30]),
        ("queue submit", ["mail", "--delay", "nan"]),
        ("queue submit", ["mail", "--delay", "inf"]),
        ("queue purge", ["--days", "nan"]),
    ],
)
def test_a_number_no_database_holds_is_a_wrong_argument(
    chassis: Chassis, command: str, argv: list[str]
) -> None:
    status, _, text = run(chassis, "operator", command, *argv)
    assert 400 <= status < 500, text


def test_theme_check_reads_only_the_project_for_a_remote_operator(
    chassis: Chassis, project_root: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    tmp_path = tmp_path_factory.mktemp("elsewhere")
    outside, page = tmp_path / "outside.html", project_root / "page.html"
    for file in (outside, page, project_root / "data" / "inner.html"):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("<p style='color: #abcdef'>", encoding="utf-8")
    assert "#abcdef" in run(chassis, "operator", "ui theme check", "--page", str(page))[2]
    closed = [outside, tmp_path / "missing", project_root / "data" / "inner.html", Path("/")]
    closed += [Path(str(chassis.paths.state_dir)) / "chassis.ipc"]
    for file in closed:
        said = run(chassis, "operator", "ui theme check", "--page", str(file))[2]
        assert "not allowed over the control plane" in said, file
    assert "#abcdef" in run(chassis, "admin", "ui theme check", "--page", str(outside))[2]
