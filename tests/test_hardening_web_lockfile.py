"""Hardening phase 9: a seeded web app installs what its lockfile pins and audits it in CI."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from kdx_core.cli.init_project import build_files, project_from_inputs

from .test_ui_test import Recorder, run, web_project


@pytest.mark.parametrize(
    ("lock", "expected"),
    [
        ("package-lock.json", ["ci"]),
        ("pnpm-lock.yaml", ["install", "--frozen-lockfile"]),
        ("bun.lock", ["install", "--frozen-lockfile"]),
    ],
)
def test_install_keeps_to_an_existing_lockfile(
    tmp_path: Path, lock: str, expected: list[str]
) -> None:
    root = web_project(tmp_path, modules=False, lock=lock)
    recorder = Recorder()
    report = run(root, runner=recorder, install=True)
    assert recorder.calls[0][0][1:] == expected and report.ok


def test_a_first_install_asks_to_commit_the_lockfile(tmp_path: Path) -> None:
    root = web_project(tmp_path, modules=False)

    def writes_a_lockfile(command, cwd, env, timeout):  # type: ignore[no-untyped-def]
        if command[1:] == ["install"]:
            (cwd / "package-lock.json").write_text("{}", encoding="utf-8")
        return 0, "ok"

    report = run(root, runner=writes_a_lockfile, install=True)
    install = next(step for step in report.steps if step.name == "install")
    assert "commit it" in install.detail and "package-lock.json" in install.detail


@pytest.mark.parametrize(
    ("pm", "install", "audit"),
    [
        ("npm", "npm ci", "npm audit --audit-level=high"),
        ("pnpm", "pnpm install --frozen-lockfile", "pnpm audit --audit-level high"),
        ("bun", "bun install --frozen-lockfile", "bun audit --audit-level=high"),
    ],
)
def test_the_seeded_ci_audits_the_web_app(pm: str, install: str, audit: str) -> None:
    files = build_files(project_from_inputs("webby", ui="react", pm=pm))
    workflow = yaml.safe_load(files[".github/workflows/ci.yml"])
    web = workflow["jobs"]["web"]
    assert web["defaults"]["run"]["working-directory"] == "web"
    runs = [step.get("run", "") for step in web["steps"]]
    assert any(install in line and "::warning::" in line for line in runs)
    assert audit in runs
    assert "check" in workflow["jobs"]


def test_a_project_without_an_app_tier_gets_no_web_job() -> None:
    files = build_files(project_from_inputs("plain"))
    workflow = yaml.safe_load(files[".github/workflows/ci.yml"])
    assert list(workflow["jobs"]) == ["check"]
