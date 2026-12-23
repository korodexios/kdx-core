"""'kdx guide': the agent guide and the command reference of the installed version."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.cli.guide import GuideError, guide_text, search, section, sections
from kdx_core.version import __version__

REPO_ROOT = Path(__file__).resolve().parent.parent
FILES = {"agents": "docs/AGENTS_GUIDE.md", "cli": "docs/CLI_REFERENCE.md"}


def run(capsys: pytest.CaptureFixture[str], root: Path, *argv: str) -> tuple[int, str, str]:
    code = main(["--home", str(root), "--no-log-file", "guide", *argv])
    printed = capsys.readouterr()
    return code, printed.out, printed.err


@pytest.mark.parametrize("which", FILES)
def test_the_guides_are_the_ones_in_docs(which: str) -> None:
    assert guide_text(which) == (REPO_ROOT / FILES[which]).read_text(encoding="utf-8")


def test_the_wheel_carries_both() -> None:
    wheel = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for path in FILES.values():
        assert re.search(rf'^"{re.escape(path)}" = "kdx_core/resources/', wheel, re.MULTILINE)


def test_the_whole_guide_is_printed(project_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, project_root)
    assert code == 0
    assert out.rstrip("\n") == guide_text("agents").rstrip("\n")


def test_one_section_by_number_or_by_words() -> None:
    text = guide_text("agents")
    bus = section(text, "6")
    assert bus.startswith("## 6. Event Bus\n")
    assert "\n## " not in bus
    assert section(text, "event bus") == bus
    assert section(guide_text("cli"), "exit codes").startswith("## Exit codes")


def test_a_heading_in_a_code_block_is_no_section() -> None:
    text = "# T\n\n## 1. One\n\n```toml\n## 2. not a heading\n```\n\n## 2. Two\nend\n"
    assert sections(text) == ["1. One", "2. Two"]
    assert "not a heading" in section(text, "1")
    assert section(text, "2") == "## 2. Two\nend"


def test_an_unknown_section_names_the_ones_there_are(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(GuideError, match=r"6\. Event Bus"):
        section(guide_text("agents"), "99")
    code, out, err = run(capsys, project_root, "--section", "99")
    assert code != 0
    assert not out
    assert "6. Event Bus" in err


def test_a_search_names_the_section_and_line_of_each_hit(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = "# T\n\n## 1. One\nan Apple\n\n## 2. Two\nnone\napple pie\n"
    assert search(text, "apple") == [("1. One", 4, "an Apple"), ("2. Two", 8, "apple pie")]
    code, out, _ = run(capsys, project_root, "cli", "--search", "core.ui.frame")
    assert code == 0
    assert "core.ui.frame" in out
    code, _, err = run(capsys, project_root, "--search", "zzz-not-there")
    assert code != 0
    assert "zzz-not-there" in err


def test_the_contents_alone(project_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, project_root, "--contents")
    assert code == 0
    assert out.splitlines() == sections(guide_text("agents"))


def test_an_agent_reads_both_over_mcp() -> None:
    from kdx_core.modules.mcp_server.guides import guide_resources

    found = {item.uri: item.read() for item in guide_resources()}
    assert found == {"kdx://core/guide": guide_text("agents"), "kdx://core/cli": guide_text("cli")}


def test_a_new_project_names_the_command_and_the_address_of_its_version() -> None:
    from kdx_core.cli.init_project import build_files, project_from_inputs

    seeded = build_files(project_from_inputs("my_desk"))
    address = f"https://github.com/korodexios/kdx-core/blob/v{__version__}/docs/AGENTS_GUIDE.md"
    assert "`kdx guide`" in seeded["docs/AGENTS_GUIDE.md"]
    assert address in seeded["docs/AGENTS_GUIDE.md"]
    assert "kdx guide" in seeded["AGENTS.md"]
    assert "kdx guide" in seeded["AGENT_PLAYBOOK.md"]


def test_a_search_stays_in_the_section_asked_for(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = run(capsys, project_root, "--search", "event", "--section", "6")
    assert code == 0
    assert [line for line in out.splitlines() if line.startswith("## ")] == ["## 6. Event Bus"]


def test_words_that_fit_several_sections_name_those_alone() -> None:
    text = "## 1. Red bus\n\n## 2. Blue bus\n\n## 3. Tram\n"
    with pytest.raises(GuideError) as caught:
        section(text, "bus")
    assert "1. Red bus; 2. Blue bus" in str(caught.value)
    assert "Tram" not in str(caught.value)
