"""The CI workflow is a contract: its shape is asserted, not remembered."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
MACOS = WORKFLOW.with_name("macos.yml")


def raw() -> str:
    """Return the workflow source, because some failures are textual."""
    return WORKFLOW.read_text(encoding="utf-8")


def parsed() -> dict[str, Any]:
    """Return the workflow as data."""
    data = yaml.safe_load(raw())
    assert isinstance(data, dict), "ci.yml is not a mapping"
    return data


def triggers(data: dict[str, Any]) -> dict[str, Any]:
    """Return the trigger block; YAML reads the bare `on:` key as boolean True."""
    block = data.get("on", data.get(True))
    assert isinstance(block, dict), "ci.yml has no triggers"
    return block


def jobs(data: dict[str, Any]) -> dict[str, Any]:
    """Return the job mapping."""
    assert isinstance(data["jobs"], dict)
    return data["jobs"]


def test_workflow_is_valid_yaml_and_named() -> None:
    assert parsed()["name"] == "CI"


def test_no_escaped_expression_survives_in_the_source() -> None:
    """A backslashed expression parses as YAML and renders as a literal."""
    assert "\\${{" not in raw() + MACOS.read_text(encoding="utf-8")


def test_triggers_cover_branch_pull_and_tag_release() -> None:
    block = triggers(parsed())
    push = block["push"]
    assert push["branches"] == ["main"]
    assert push["tags"] == ["v*"]
    assert "pull_request" in block
    assert "workflow_dispatch" in block


def test_concurrency_cancels_stale_runs() -> None:
    concurrency = parsed()["concurrency"]
    assert concurrency["cancel-in-progress"] is True


def test_matrix_is_planned_by_the_prepare_job() -> None:
    data = parsed()
    portability = jobs(data)["portability"]
    assert portability["needs"] == ["prepare"]
    matrix = portability["strategy"]["matrix"]
    assert isinstance(matrix, str) and "fromJson(needs.prepare.outputs.matrix)" in matrix
    assert portability["strategy"]["fail-fast"] is False
    prepare = jobs(data)["prepare"]
    assert "matrix" in prepare["outputs"]
    body = str(prepare)
    assert "full_matrix=" in body and "trimmed_matrix=" in body
    assert "refs/tags/v*" in body


def planned(ref: str, event: str) -> set[tuple[str, str]]:
    """Return what the plan step itself answers for a push of *ref*, run as the runner would."""
    script = next(step for step in jobs(parsed())["prepare"]["steps"] if step.get("id") == "pick")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "out"
        env = {**os.environ, "GITHUB_REF": ref, "GITHUB_EVENT_NAME": event}
        env["GITHUB_OUTPUT"] = str(out)
        subprocess.run(["bash", "-c", script["run"]], env=env, check=True, capture_output=True)
        matrix = json.loads(out.read_text(encoding="utf-8").removeprefix("matrix="))
    return {(leg["os"], leg["python"]) for leg in matrix["include"]}


@pytest.mark.skipif(
    os.name == "nt" or shutil.which("bash") is None, reason="the plan step is a bash script"
)
def test_a_tag_does_not_wait_for_a_mac() -> None:
    """The same commit met macOS on main; a missing machine must not paint a release red."""
    pythons = ("3.11", "3.12", "3.13")
    windows = {("windows-latest", python) for python in pythons}
    assert planned("refs/tags/v1.2.3", "push") == windows
    assert planned("refs/heads/main", "push") == {("windows-latest", "3.13")}
    assert planned("refs/pull/7/merge", "pull_request") == windows
    assert planned("refs/heads/main", "workflow_dispatch") == windows


def test_macos_is_a_run_of_its_own_with_the_same_checks() -> None:
    """GitHub often has no Mac; its absence must not paint the CI of the project red."""
    assert "macos" not in str(jobs(parsed())).lower()
    data = yaml.safe_load(MACOS.read_text(encoding="utf-8"))
    block = triggers(data)
    assert data["name"] == "macOS" and data["permissions"] == {"contents": "read"}
    assert block["push"] == {"branches": ["main"]}
    assert {"pull_request", "workflow_dispatch"} <= set(block)
    job = jobs(data)["check"]
    assert job["runs-on"] == "macos-latest"
    pythons = job["strategy"]["matrix"]["python"]
    assert '["3.13"]' in pythons and '["3.11","3.12","3.13"]' in pythons

    def same(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return the steps of a Unix machine without what names a platform."""
        kept = [step for step in steps if "runner.os == 'Windows'" not in str(step.get("if"))]
        kept = [step for step in kept if "lo0" not in str(step.get("run"))]
        return [{key: value for key, value in step.items() if key != "if"} for step in kept]

    assert same(job["steps"]) == same(jobs(parsed())["check"]["steps"])


def test_portability_legs_report_without_blocking_the_release() -> None:
    """Linux is the release bar; a macOS or Windows leg is a warning, not a hold.

    `continue-on-error` does not cover a leg that never gets a machine (it counts as
    cancelled), so those legs live in a job the release does not need, directly or not.
    """
    data = jobs(parsed())
    check, portability = data["check"], data["portability"]
    assert check["runs-on"] == "ubuntu-latest" and "continue-on-error" not in check
    assert check["strategy"]["matrix"]["python"] == ["3.11", "3.12", "3.13"]
    assert "needs" not in check and "needs" not in data["package"]
    assert "portability" not in data["release"]["needs"]
    assert portability["continue-on-error"] is True
    assert portability["steps"] == check["steps"], "every platform runs the same checks"
    plan = str(data["prepare"])
    assert "windows-latest" in plan and 'ubuntu-latest",' not in plan


def test_no_job_condition_reads_the_matrix() -> None:
    """A job-level `if` cannot see `matrix`; only a step-level one can."""
    for name, job in jobs(parsed()).items():
        condition = str(job.get("if", ""))
        assert "matrix" not in condition, f"{name} reads matrix in a job-level if"


def test_release_waits_for_checks_and_only_runs_on_tags() -> None:
    release = jobs(parsed())["release"]
    assert set(release["needs"]) == {"check", "package"}
    assert "startsWith(github.ref, 'refs/tags/v')" in str(release["if"])
    body = str(release["steps"])
    assert "gh release create" in body and "gh release upload" in body
    assert "--verify-tag" in body


def test_what_is_released_is_what_the_package_audit_checked() -> None:
    """One build: made and checked in the package job, handed on, published twice."""
    data = jobs(parsed())
    steps = data["package"]["steps"]
    names = [str(step.get("name")) for step in steps]
    handed = steps[-1]
    assert handed["uses"].startswith("actions/upload-artifact@"), "the hand-over is the last step"
    assert "refs/tags/v" in handed["if"], "a pull request's ref name is no artifact name"
    for name in ("release", "pypi"):
        taken = [s for s in data[name]["steps"] if "download-artifact@" in str(s.get("uses"))]
        assert [step["with"]["name"] for step in taken] == [handed["with"]["name"]], name
        assert "uv build" not in str(data[name]), name
    assert names.index("The tag is the version") < names.index("Build wheel and sdist")
    assert "exit 1" in steps[names.index("The tag is the version")]["run"]


def test_only_the_release_may_write_and_it_runs_no_project_code() -> None:
    data = parsed()
    assert data["permissions"] == {"contents": "read"}
    writers = [name for name, job in jobs(data).items() if "write" in str(job.get("permissions"))]
    assert writers == ["release", "pypi"]
    ran = " ".join(str(step.get("run", "")) for step in jobs(data)["release"]["steps"])
    assert not re.search(r"\b(uvx?|pip|pytest|make|npm)\b", ran), ran
    assert "git push" not in raw()


def test_every_action_is_pinned_to_a_commit_and_a_bot_proposes_the_next() -> None:
    """A tag can be moved to other code; the comment says which release the commit is."""
    used = re.findall(r"uses: (.+)", raw() + MACOS.read_text(encoding="utf-8"))
    assert used
    for line in used:
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", line), line
    bot = yaml.safe_load((REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert [item["package-ecosystem"] for item in bot["updates"]] == ["github-actions"]


def test_no_checkout_leaves_its_token_for_the_code_that_runs_next() -> None:
    macos = jobs(yaml.safe_load(MACOS.read_text(encoding="utf-8")))["check"]
    for name, job in [*jobs(parsed()).items(), ("macos", macos)]:
        for step in job.get("steps", []):
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False, name


def test_the_web_templates_and_the_lowest_versions_are_tried() -> None:
    data = jobs(parsed())
    assert data["web"]["strategy"]["matrix"]["tier"] == ["vue", "react"]
    web = str(data["web"]["steps"])
    assert all(word in web for word in ("--ui", "npm run typecheck", "npm test", "npm run build"))
    assert "--resolution lowest-direct" in str(data["lowest"]["steps"])


def test_package_audit_runs_before_release() -> None:
    data = parsed()
    assert "package" in jobs(data)
    assert "package" in jobs(data)["release"]["needs"]
    body = str(jobs(data)["package"])
    assert "uv build" in body and "tar" in body
    assert "pip-audit" in body, "the shipped dependency tree must be audited before release"


def test_jobs_that_need_the_tree_check_it_out() -> None:
    """Only the matrix planner runs without a checkout; the rest read the tree."""
    data = parsed()
    for name in ("check", "package", "release"):
        body = str(jobs(data)[name].get("steps", ""))
        assert "actions/checkout@" in body, name
    prepare = str(jobs(data)["prepare"].get("steps", ""))
    assert "actions/checkout@" not in prepare


def test_distribution_legs_run_the_shared_script_without_gating_the_release() -> None:
    data = parsed()
    distros = jobs(data)["distros"]
    assert distros["continue-on-error"] is True
    images = distros["strategy"]["matrix"]["image"]
    families = ("debian", "ubuntu", "fedora", "alpine", "archlinux", "python:3.11", "python:3.13")
    for family in families:
        assert any(str(image).startswith(family) for image in images), family
    body = str(distros["steps"])
    assert "actions/checkout@" in body and "scripts/distro-check.sh" in body
    assert "distros" not in jobs(data)["release"]["needs"]
    assert (REPO_ROOT / "scripts" / "distro-check.sh").is_file()


def test_macos_gets_every_loopback_alias_the_attack_tests_send_from() -> None:
    """macOS lo0 holds 127.0.0.1 alone; a test whose address is missing skips, not runs."""
    steps = jobs(yaml.safe_load(MACOS.read_text(encoding="utf-8")))["check"]["steps"]
    found = [step for step in steps if "lo0 alias" in str(step.get("run", ""))]
    assert len(found) == 1, found
    names = [str(step.get("name", "")) for step in steps]
    assert names.index(found[0]["name"]) < names.index("Verify the chassis (make check)")
    given = set(re.search(r"for n in ([\d ]+);", found[0]["run"]).group(1).split())  # type: ignore[union-attr]
    used: set[str] = set()
    for name in ("test_attack_signin.py", "test_attacks.py"):
        text = (REPO_ROOT / "tests" / name).read_text(encoding="utf-8")
        used |= set(re.findall(r"_from\((\d+)\)", text))
        used |= set(re.findall(r'"127\.0\.0\.(\d+)"', text)) - {"1"}
    assert used and used <= given, sorted(used - given)


def test_pypi_is_off_by_default_last_and_without_a_stored_token() -> None:
    job = jobs(parsed())["pypi"]
    assert job["needs"] == ["release"]
    assert "refs/tags/v" in job["if"] and "vars.PUBLISH_TO_PYPI == 'true'" in job["if"]
    assert job["permissions"] == {"id-token": "write"} and "secrets." not in str(job)
    assert job["environment"]["name"] == "pypi"
    # The step that may publish runs reviewed code: a branch or tag of the action could move.
    publish = job["steps"][-1]["uses"]
    assert re.fullmatch(r"pypa/gh-action-pypi-publish@[0-9a-f]{40}", publish), publish


def test_the_package_audit_checks_what_an_index_would_take() -> None:
    """An index never takes a version twice: metadata and a real install are proved before."""
    script = "\n".join(str(step.get("run", "")) for step in jobs(parsed())["package"]["steps"])
    assert "twine check --strict dist/*" in script
    assert "--find-links dist /tmp/kdx-audit-seed" in script
