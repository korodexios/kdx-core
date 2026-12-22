"""Project templating tests: 'kdx init' writes a runnable repository."""

from __future__ import annotations

import py_compile
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from kdx_core.cli.chassis_source import index_requirement
from kdx_core.cli.commands import core_commands
from kdx_core.cli.entry import main
from kdx_core.cli.init_project import (
    DEFAULT_AUTHOR,
    ECOSYSTEM_LABELS,
    EXAMPLE_MODULES,
    ProjectError,
    build_files,
    ecosystem_key,
    init_project,
    project_from_inputs,
    validate_project_name,
)
from kdx_core.constants import ExitCode
from kdx_core.kernel.chassis import Chassis, ChassisOptions
from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.version_match import version_satisfies
from kdx_core.paths import AppPaths
from kdx_core.version import __version__


def make_project(name: str = "demo-app", **kwargs: object) -> object:
    return project_from_inputs(name, **kwargs)  # type: ignore[arg-type]


def test_project_from_inputs_normalises_the_identity() -> None:
    project = project_from_inputs("Demo-App", ecosystem="fullstack")
    assert project.package == "demo_app"
    assert project.distribution == "demo-app"
    assert project.title == "Demo App"
    assert project.script == "demo-app"
    assert project.author == DEFAULT_AUTHOR
    assert project.fullstack is True
    assert project.core_version


def test_project_names_are_validated_politely() -> None:
    assert validate_project_name("my_service").ok
    assert str(validate_project_name("My-Service").value) == "my_service"
    for bad in ("", "9lives", "kdx", "kdx_core", "has space"):
        assert not validate_project_name(bad).ok, bad
    with pytest.raises(ProjectError, match="project name is required"):
        project_from_inputs("")
    with pytest.raises(ProjectError, match="collides with the chassis"):
        project_from_inputs("kdx")
    with pytest.raises(ProjectError, match="unknown ecosystem"):
        project_from_inputs("demo_app", ecosystem="cobol")


def test_ecosystem_key_accepts_keys_and_labels() -> None:
    assert ecosystem_key("python") == "python"
    assert ecosystem_key("FULLSTACK") == "fullstack"
    assert ecosystem_key(ECOSYSTEM_LABELS[1]) == "fullstack"
    assert ecosystem_key("mainframe") == ""


def test_generated_python_files_compile(tmp_path: Path) -> None:
    project = project_from_inputs("compile_check", ecosystem="fullstack")
    files = build_files(project)  # type: ignore[arg-type]
    sources = [name for name in files if name.endswith(".py")]
    assert sources
    for name in sources:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(files[name], encoding="utf-8")
        py_compile.compile(str(target), doraise=True)


def test_generated_configuration_files_parse(tmp_path: Path) -> None:
    project = project_from_inputs("parse_check")
    files = build_files(project)  # type: ignore[arg-type]
    pyproject = tomllib.loads(files["pyproject.toml"])
    assert pyproject["project"]["name"] == "parse-check"
    assert pyproject["project"]["dependencies"][0].startswith("kdx-core")
    assert pyproject["project"]["scripts"]["parse-check"] == "parse_check.cli:main"
    config = yaml.safe_load(files["kdx.yml"])
    assert config["core"]["modules"]["extra_paths"] == ["src/parse_check/modules"]
    assert config["core"]["ipc"]["port"] == 0
    assert "\t" in files["Makefile"]
    assert files[".env.example"].startswith("# Env layer")


def test_the_seeded_module_shows_itself_on_home_with_no_extra_work() -> None:
    files = build_files(project_from_inputs("parse_check"))  # type: ignore[arg-type]
    declaration = tomllib.loads(files["src/parse_check/modules/app/kdx_module.toml"])["ui"]
    manifest = build_manifest([("app", declaration)], known_commands={"hello"})
    assert manifest["issues"] == []
    (entry,) = manifest["modules"]
    assert entry["icon"] == "play" and entry["help"]
    assert [card["opens"] for card in entry["cards"]] == ["status"]
    assert entry["panels"][0]["terminal"].endswith("hello --json")


def test_seed_ships_the_translation_convention() -> None:
    """The chassis stays locale-neutral; the seeded project owns its language."""
    project = project_from_inputs("locale_check")  # type: ignore[arg-type]
    files = build_files(project)  # type: ignore[arg-type]
    i18n = files["src/locale_check/i18n.py"]
    assert "kdx_core.kernel.i18n" in i18n
    assert "def translate(" in i18n and "def available_locales(" in i18n
    pot = files["src/locale_check/locales/locale_check.pot"]
    assert pot.startswith("# Translatable strings for")
    assert pot.count("msgstr") >= 2
    assert "Hello from {title}" in files["src/locale_check/modules/app/module.py"]
    assert "from locale_check.i18n import translate" in files["src/locale_check/cli.py"]
    assert "*.mo" in files[".gitignore"]
    bare = build_files(project_from_inputs("locale_bare", minimal=True))  # type: ignore[arg-type]
    assert "Hello from {title}" not in bare["src/locale_bare/locales/locale_bare.pot"]


def test_minimal_variant_disables_the_example_modules(tmp_path: Path) -> None:
    project = project_from_inputs("bare_things", minimal=True)
    result = init_project(tmp_path / "bare_things", project)  # type: ignore[arg-type]
    assert result.root.name == "bare_things"
    assert not (result.root / "src/bare_things/modules/app").exists()
    assert (result.root / "src/bare_things/modules/.gitkeep").is_file()
    config = yaml.safe_load((result.root / "kdx.yml").read_text(encoding="utf-8"))
    assert config["core"]["modules"]["disabled"] == list(EXAMPLE_MODULES)
    assert "modules" not in config


def test_fullstack_variant_adds_a_web_client(tmp_path: Path) -> None:
    project = project_from_inputs("web_thing", ecosystem="fullstack")
    result = init_project(tmp_path / "web_thing", project)  # type: ignore[arg-type]
    for relative in (
        "web/index.html",
        "src/web_thing/modules/web_app/module.py",
        "web/src/main.js",
        "web/src/styles.css",
        ".agents/skills/web-ui.md",
    ):
        assert (result.root / relative).is_file(), relative
    script = (result.root / "web/src/main.js").read_text(encoding="utf-8")
    assert "X-Kdx-Token" in script
    assert "api/v1/status" in script
    skills = sorted((result.root / ".agents/skills").glob("*.md"))
    assert [skill.name for skill in skills] == [
        "cli-wizard-ux.md",
        "project-setup.md",
        "verification.md",
        "web-ui.md",
    ]


def test_init_project_refuses_a_busy_directory_without_force(tmp_path: Path) -> None:
    target = tmp_path / "taken"
    target.mkdir()
    (target / "notes.txt").write_text("mine", encoding="utf-8")
    project = project_from_inputs("demo_app")
    with pytest.raises(ProjectError, match="already holds files") as error:
        init_project(target, project)  # type: ignore[arg-type]
    assert error.value.hint
    result = init_project(target, project, force=True)  # type: ignore[arg-type]
    assert (result.root / "notes.txt").is_file()
    assert (result.root / "pyproject.toml").is_file()


def test_init_command_creates_a_project(capsys, tmp_path: Path) -> None:
    target = tmp_path / "cli_project"
    args = [
        "--home",
        str(tmp_path),
        "--no-log-file",
        "--no-color",
        "--yes",
        "init",
        "cli_project",
        "--path",
        str(target),
        "--author",
        "Alice",
    ]
    assert main(args) == int(ExitCode.SUCCESS)
    captured = capsys.readouterr()
    assert "project cli_project created" in captured.out
    assert "project cli_project created" in captured.out
    pyproject = (target / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "Alice"' in pyproject
    assert (target / "src/cli_project/cli.py").is_file()
    assert (target / "src/cli_project/modules/app/module.py").is_file()


def test_init_command_rejects_a_bad_name_without_prompting(capsys, tmp_path: Path) -> None:
    args = [
        "--home",
        str(tmp_path),
        "--no-log-file",
        "--no-color",
        "--yes",
        "init",
        "9lives",
        "--path",
        str(tmp_path / "nine"),
    ]
    assert main(args) == int(ExitCode.ERROR)
    captured = capsys.readouterr()
    assert "is not a usable project name" in captured.out
    assert "kdx init my_service" in captured.out


def test_init_command_is_offered_by_the_wizard(project_root) -> None:
    paths = AppPaths.discover(root=str(project_root), environ={})
    chassis = Chassis.create(
        ChassisOptions(home=paths.root, environ={}, cli_overrides={"core.log.file_enabled": False})
    )
    commands = {command.name: command for command in core_commands(chassis)}
    assert "init" in commands
    assert commands["init"].show_in_wizard is True
    assert commands["init"].group == "core"


def test_generated_project_passes_its_own_checks(tmp_path: Path) -> None:
    """The seed must be runnable: ruff, mypy, and pytest pass inside the new project."""
    target = tmp_path / "seeded"
    args = [
        "--home",
        str(tmp_path),
        "--no-log-file",
        "--no-color",
        "--yes",
        "init",
        "seeded",
        "--path",
        str(target),
        "--ecosystem",
        "python",
    ]
    assert main(args) == int(ExitCode.SUCCESS)
    for tool, tool_args in (
        ("ruff", ["-m", "ruff", "check", "src", "tests"]),
        ("mypy", ["-m", "mypy"]),
        ("pytest", ["-m", "pytest", "-q", "--color", "no"]),
    ):
        completed = subprocess.run(
            [sys.executable, *tool_args],
            cwd=str(target),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        assert completed.returncode == 0, f"{tool}: {completed.stdout}\n{completed.stderr}"


def test_chassis_dependency_follows_the_source_choice() -> None:
    """A seed takes the chassis from the index; a git source pins the release tag."""
    git = build_files(project_from_inputs("git_child", chassis_source="git"))  # type: ignore[arg-type]
    index = build_files(project_from_inputs("index_child", chassis_source="index"))  # type: ignore[arg-type]
    assert f"git+https://github.com/korodexios/kdx-core.git@v{__version__}" in git["pyproject.toml"]
    floor = index_requirement(__version__)
    assert floor not in git["pyproject.toml"]
    assert floor in index["pyproject.toml"]
    assert "git+" not in index["pyproject.toml"]
    assert project_from_inputs("dflt").chassis_source == "index"  # type: ignore[arg-type]
    with pytest.raises(ProjectError, match="unknown chassis source"):
        project_from_inputs("bad", chassis_source="svn")  # type: ignore[arg-type]


def test_the_index_requirement_stops_before_a_release_that_may_break() -> None:
    """While 0.x a MINOR may break a project, so a new one must not take it unasked."""
    assert index_requirement("0.20.3") == "kdx-core>=0.20.3,<0.21"
    assert index_requirement("0.9.0") == "kdx-core>=0.9.0,<0.10"
    assert index_requirement("1.4.2") == "kdx-core>=1.4.2,<2"
    assert version_satisfies(__version__, index_requirement(__version__).removeprefix("kdx-core"))


def test_free_text_fields_never_break_the_pyproject() -> None:
    """Quotes and backslashes in the author or description must still parse as TOML."""
    author = 'Ann "Alice" M\\'
    description = 'Backs up C:\\data "nightly"'
    project = project_from_inputs(  # type: ignore[arg-type]
        "quoted", author=author, description=description
    )
    parsed = tomllib.loads(build_files(project)["pyproject.toml"])
    assert parsed["project"]["authors"] == [{"name": author}]
    assert parsed["project"]["description"] == description


def test_default_author_reads_git_or_falls_back(monkeypatch) -> None:
    from kdx_core.cli import init_project as module

    monkeypatch.setattr(module.shutil, "which", lambda name: None)
    assert module.default_author() == DEFAULT_AUTHOR

    class Done:
        stdout = "Ada Lovelace\n"

    monkeypatch.setattr(module.shutil, "which", lambda name: "git")
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: Done())
    assert module.default_author() == "Ada Lovelace"

    def broken(*_a: object, **_k: object) -> None:
        raise OSError("no git")

    monkeypatch.setattr(module.subprocess, "run", broken)
    assert module.default_author() == DEFAULT_AUTHOR


def test_the_static_page_fits_a_phone_and_signs_people_in_itself(tmp_path: Path) -> None:
    project = project_from_inputs("web_phone", ui="static")
    result = init_project(tmp_path / "web_phone", project)  # type: ignore[arg-type]
    page = (result.root / "web/index.html").read_text(encoding="utf-8")
    assert '<meta name="viewport" content="width=device-width, initial-scale=1" />' in page
    assert '<form id="sign-in" hidden>' in page  # the console may be on a port of its own
    assert 'href="/api/v1/ui/theme.css"' in page
