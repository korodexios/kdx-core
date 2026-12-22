"""'kdx brief' and 'kdx proposal': the goal interview and core-change notes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from kdx_core.cli import proposal_paths
from kdx_core.cli.brief import (
    PENDING,
    brief_template,
    parse_brief,
    pending,
    render_brief,
)
from kdx_core.cli.entry import main
from kdx_core.cli.init_project import build_files, project_from_inputs
from kdx_core.cli.proposal import next_number, proposal_template, slugify

from .test_cli_v2 import base_args, write_root

ANSWERS = [
    "--goal", "keep a ledger of backups",
    "--users", "one operator",
    "--features", "list; verify; alert",
    "--non-goals", "no cloud",
    "--done", "stale backup exits 1",
]  # fmt: skip


def run(root: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = main([*base_args(root), *argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_the_empty_brief_names_every_missing_answer() -> None:
    template = brief_template()
    assert template.count(PENDING) == 7
    assert pending(parse_brief(template)) == [
        "goal", "users", "features", "non_goals", "done"
    ]  # fmt: skip


def test_a_brief_survives_a_render_and_parse_round_trip() -> None:
    answers = {"goal": "g", "users": "u", "features": "a; b", "non_goals": "n", "done": "d"}
    parsed = parse_brief(render_brief(answers))
    assert parsed == answers
    assert pending(parsed) == []


def test_kdx_brief_writes_the_file_from_flags_and_check_passes(capsys, project_root: Path) -> None:
    write_root(project_root)
    code, _, _ = run(project_root, capsys, "brief", *ANSWERS)
    target = project_root / "docs" / "BRIEF.md"
    assert code == 0 and "- verify" in target.read_text(encoding="utf-8")
    code, out, _ = run(project_root, capsys, "brief", "--check", "--json")
    assert code == 0 and json.loads(out) == {
        "file": str(target), "complete": True, "pending": []
    }  # fmt: skip


def test_kdx_brief_without_answers_is_incomplete_and_exits_1(capsys, project_root: Path) -> None:
    write_root(project_root)
    code, _, err = run(project_root, capsys, "brief", "--goal", "only a goal")
    assert code == 1 and "incomplete" in err
    code, out, _ = run(project_root, capsys, "brief", "--check", "--json")
    payload = json.loads(out)
    assert code == 1 and "goal" not in payload["pending"] and "users" in payload["pending"]


def test_a_later_run_keeps_earlier_answers(capsys, project_root: Path) -> None:
    write_root(project_root)
    run(project_root, capsys, "brief", *ANSWERS)
    code, _, _ = run(project_root, capsys, "brief", "--goal", "a new goal")
    text = (project_root / "docs" / "BRIEF.md").read_text(encoding="utf-8")
    assert code == 0 and "a new goal" in text and "one operator" in text


def test_check_without_a_file_says_so(capsys, project_root: Path) -> None:
    write_root(project_root)
    code, _, err = run(project_root, capsys, "brief", "--check")
    assert code == 1 and "does not exist" in err


def test_proposals_are_numbered_listed_and_use_the_template(capsys, project_root: Path) -> None:
    write_root(project_root)
    code, out, _ = run(project_root, capsys, "proposal", "new", "Queue ignores stop!", "--json")
    first = json.loads(out)
    assert code == 0 and first["number"] == "001"
    assert Path(first["file"]).name == "001-queue-ignores-stop.md"
    code, out, _ = run(project_root, capsys, "proposal", "new", "Second", "--json")
    assert json.loads(out)["number"] == "002"
    text = Path(first["file"]).read_text(encoding="utf-8")
    assert text.startswith("# 001 - Queue ignores stop!") and "core-proposal 001" in text
    code, out, _ = run(project_root, capsys, "proposal", "list", "--json")
    rows = json.loads(out)["proposals"]
    assert [row["number"] for row in rows] == ["001", "002"]
    assert rows[0]["status"].startswith("proposed")
    code, out, _ = run(project_root, capsys, "proposal", "list")
    assert code == 0 and "Second" in out


def test_proposal_list_is_empty_at_first(capsys, project_root: Path) -> None:
    write_root(project_root)
    code, out, _ = run(project_root, capsys, "proposal", "list")
    assert code == 0 and "no proposals" in out


def test_proposal_helpers(tmp_path: Path) -> None:
    assert slugify("  Hello, World! ") == "hello-world"
    assert slugify("!!!") == ""
    assert next_number(tmp_path / "missing") == "001"
    assert proposal_template().startswith("# NNN - Title")


def test_init_seeds_the_brief_and_points_agents_at_it() -> None:
    files = build_files(project_from_inputs("brief_check"))  # type: ignore[arg-type]
    assert files["docs/BRIEF.md"] == brief_template()
    assert "docs/BRIEF.md" in files["AGENTS.md"]
    assert "kdx brief --check" in files["AGENTS.md"]
    assert "kdx proposal new" in files["AGENT_PLAYBOOK.md"]
    assert "core.proposals.dir" in files["docs/CONVENTIONS.md"]
    assert "handed to the owner" in files["docs/CONVENTIONS.md"]


# -- where proposals live (010) -----------------------------------------------------------

NAMED_ROOT = "core:\n  name: v2cli\n  project:\n    name: Demo Shop\n  ipc:\n    enabled: false\n"


def test_proposal_default_dir_is_outside_project(
    capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project"
    data = tmp_path / "data"
    monkeypatch.setattr(proposal_paths, "user_data_dir", lambda: data)  # same rule on every OS
    write_root(project_root, NAMED_ROOT)
    code, out, _ = run(project_root, capsys, "proposal", "new", "Outside", "--json")
    written = Path(json.loads(out)["file"])
    assert code == 0
    assert written == data / "kdx" / "proposals" / "demo-shop" / "001-outside.md"
    assert written.is_file()
    assert not (project_root / "docs").exists()
    code, out, _ = run(project_root, capsys, "proposal", "list", "--json")
    assert [row["number"] for row in json.loads(out)["proposals"]] == ["001"]


def test_proposal_dir_from_config(capsys, tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    target = tmp_path / "x"
    write_root(project_root, NAMED_ROOT + f"  proposals:\n    dir: {target}\n")
    code, out, _ = run(project_root, capsys, "proposal", "new", "Configured", "--json")
    assert code == 0
    assert Path(json.loads(out)["file"]) == target / "001-configured.md"


def test_proposal_dir_inside_project_is_refused(capsys, tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    inside = project_root / "notes"
    link = tmp_path / "link"
    project_root.mkdir(parents=True, exist_ok=True)
    link.symlink_to(project_root, target_is_directory=True)
    for configured in (inside, project_root, link / "sub"):
        text = NAMED_ROOT + f"  proposals:\n    dir: {configured}\n"
        write_root(project_root, text)
        for argv in (("new", "Nope"), ("list",), ("show", "1")):
            code, _, err = run(project_root, capsys, "proposal", *argv)
            assert code == 3 and "core.proposals.dir" in err
        assert not inside.exists() and not (project_root / "sub").exists()
        assert not any(project_root.glob("**/*.md"))


def test_proposal_dir_is_expanded_and_has_no_project_suffix(
    capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # Path.home() on Windows
    write_root(project_root, NAMED_ROOT + "  proposals:\n    dir: ~/props\n")
    code, out, _ = run(project_root, capsys, "proposal", "new", "Home", "--json")
    assert code == 0 and Path(json.loads(out)["file"]) == tmp_path / "props" / "001-home.md"


def test_the_template_says_a_proposal_is_handed_to_the_owner() -> None:
    first = proposal_template().split("\n\n")[2]
    assert "never committed" in first and "owner" in first


def test_no_core_proposals_folder_anywhere() -> None:
    root = Path(__file__).resolve().parent.parent
    needle = "docs/core-" + "proposals"
    hits = [
        str(path.relative_to(root))
        for folder in ("src", "docs", "tests")
        for path in (root / folder).rglob("*")
        if path.is_file()
        and path.suffix in {".py", ".md", ".txt", ".yml", ".json", ".po", ".pot"}
        and needle in path.read_text(encoding="utf-8", errors="replace")
    ]
    for name in ("llms.txt", "README.md", "CONTRIBUTING.md"):
        if needle in (root / name).read_text(encoding="utf-8"):
            hits.append(name)
    assert hits == []


def test_relative_proposal_dir_is_read_against_the_project_not_the_cwd(
    capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    write_root(project_root, NAMED_ROOT + "  proposals:\n    dir: docs/core-" + "proposals\n")
    code, _, err = run(project_root, capsys, "proposal", "new", "Escape")
    assert code == 3 and "core.proposals.dir" in err and str(project_root) in err
    assert not (elsewhere / "docs").exists() and not (project_root / "docs").exists()
    write_root(project_root, NAMED_ROOT + "  proposals:\n    dir: ../outside\n")
    code, out, _ = run(project_root, capsys, "proposal", "new", "Fine", "--json")
    assert code == 0 and Path(json.loads(out)["file"]) == tmp_path / "outside" / "001-fine.md"


def test_default_folder_inside_the_project_names_the_folder(
    capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = tmp_path / "project"
    monkeypatch.setattr(proposal_paths, "user_data_dir", lambda: project_root / "share")
    write_root(project_root, NAMED_ROOT)
    code, _, err = run(project_root, capsys, "proposal", "new", "Inside")
    assert code == 3 and "share" in err and "XDG_DATA_HOME" in err


def test_raised_in_uses_the_configured_project_name(capsys, tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    write_root(project_root, NAMED_ROOT)
    code, out, _ = run(project_root, capsys, "proposal", "new", "Named", "--json")
    assert code == 0
    assert "Raised in: Demo Shop" in Path(json.loads(out)["file"]).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("platform", "env", "expected"),
    [
        ("linux", {"XDG_DATA_HOME": "xdg"}, "xdg"),
        ("linux", {}, ".local/share"),
        ("darwin", {"XDG_DATA_HOME": "xdg"}, "Library/Application Support"),
        ("win32", {"LOCALAPPDATA": "local"}, "local"),
        ("win32", {}, "AppData/Local"),
    ],
)
def test_user_data_dir_follows_each_platforms_rule(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    env: dict[str, str],
    expected: str,
) -> None:
    for name in ("XDG_DATA_HOME", "LOCALAPPDATA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for name, value in env.items():
        monkeypatch.setenv(name, str(tmp_path / value))
    monkeypatch.setattr(sys, "platform", platform)
    assert proposal_paths.user_data_dir().parts == (tmp_path / expected).parts
