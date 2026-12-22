"""Hardening phase 11: a child process does not inherit the daemon's secret variables."""

from __future__ import annotations

import json
import sys

import pytest

from kdx_core.kernel.process import ProcessSupervisor

PY = sys.executable
DUMP = "import json, os; print(json.dumps(dict(os.environ)))"
SECRETS = {
    "KDX_CORE__IPC__TOKEN": "shared-admin-token",
    "KDX_MODULES__WEBHOOKS__SECRET": "hook-secret",
    "KDX_MODULES__S3__API_KEY": "s3-key",
}
PLAIN = {"KDX_CORE__LOG__LEVEL": "debug", "KDX_LOCALE": "sk", "PATH_EXTRA_PROBE": "1"}


@pytest.fixture()
def environ(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {**SECRETS, **PLAIN}.items():
        monkeypatch.setenv(name, value)


def child_env(**options: object) -> dict[str, str]:
    result = ProcessSupervisor().run([PY, "-c", DUMP], tail_lines=None, **options)  # type: ignore[arg-type]
    assert result.ok, result.stderr
    return dict(json.loads(result.stdout))


def test_secret_variables_stay_in_the_daemon(environ: None) -> None:
    seen = child_env()
    assert not set(SECRETS) & set(seen)
    assert {name: seen[name] for name in PLAIN} == PLAIN  # everything else still passes


def test_an_explicit_env_entry_reaches_the_child(environ: None) -> None:
    seen = child_env(env={"KDX_CORE__IPC__TOKEN": "given-on-purpose"})
    assert seen["KDX_CORE__IPC__TOKEN"] == "given-on-purpose"
    assert "KDX_MODULES__WEBHOOKS__SECRET" not in seen


def test_env_inherit_secrets_keeps_the_old_behaviour(environ: None) -> None:
    seen = child_env(env_inherit_secrets=True)
    assert {name: seen[name] for name in SECRETS} == SECRETS
