"""A project never publishes what signs people in: a commit holds no session key, no user."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.owner_secret import OWNER_FILE
from kdx_core.kernel.ui_session import SECRET_FILE
from kdx_core.security.host_state import HOST_STATE, exposed, git_checks

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
MADE = (
    "session.key",
    "owner.key",
    "users.json",
    "users.json.lock",
    "users.json.tmp.12.34",
    "users.seen.json",
    "audit.jsonl",
    "audit.jsonl.1",
    "jobs/queue.sqlite3",
    "limiters/api.json",
    "db/main.sqlite3",
    "ui/prefs-ana.json",
    "txn/1-ab.json",
)


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True)
    return done.stdout


def test_a_new_project_commits_none_of_the_machines_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert {SECRET_FILE, OWNER_FILE} <= set(MADE)
    assert main(["init", "orchard", "--yes", "--author", "T"]) == 0
    root = tmp_path / "orchard"
    for name in (*MADE, "keep/me.txt"):
        (root / "data" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "data" / name).write_text("x", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    staged = [name for name in git(root, "ls-files").splitlines() if name.startswith("data/")]
    assert staged == ["data/keep/me.txt"]
    assert exposed(root, root / "data") == []


def test_the_doctor_names_a_key_git_would_publish(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "session.key").write_text("x", encoding="utf-8")
    assert git_checks(tmp_path, data) == []  # no repository, nothing to publish
    git(tmp_path, "init", "-q")
    [check] = git_checks(tmp_path, data)
    assert "data/session.key" in check.message and "data/*.key" in check.hint
    (tmp_path / ".gitignore").write_text("\n".join(HOST_STATE), encoding="utf-8")
    assert git_checks(tmp_path, data) == []
    git(tmp_path, "add", "-f", "data/session.key")
    assert git_checks(tmp_path, data)  # ignored now, but already committed


def test_this_repository_ignores_the_same_files() -> None:
    lines = (Path(__file__).parents[1] / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert set(HOST_STATE) <= set(lines)
