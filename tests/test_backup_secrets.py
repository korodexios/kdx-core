"""A backup never carries the session secret: a stolen copy must not forge a console cookie.

The cookie key is HMAC(data/session.key, the token hash kept in users.json). Both files sat
in data/, so a backup held everything needed to mint a valid session. The backup now keeps
users.json (people and roles survive a restore) but never data/session.key, whatever the
include and exclude lists say; after a restore people simply sign in again.
"""

from __future__ import annotations

from pathlib import Path

from korodexios_core.modules.backup_engine import BackupEngineModule
from tests.test_chassis import build_chassis


def _project(project_root: Path) -> Path:
    data = project_root / "data"
    data.mkdir(exist_ok=True)
    (data / "users.json").write_text("{}\n", encoding="utf-8")
    (data / "session.key").write_bytes(b"k" * 32)
    (data / "owner.key").write_bytes(b"o" * 32)
    (data / "notes.txt").write_text("keep\n", encoding="utf-8")
    return data


def _planned(module: BackupEngineModule, **overrides: object) -> set[str]:
    plan = module.plan(**overrides)
    return {path.relative_to(plan.settings.source).as_posix() for path in plan.files}


def test_the_session_secret_stays_out_of_every_backup(project_root: Path) -> None:
    _project(project_root)
    chassis = build_chassis(project_root)
    chassis.initialize()
    try:
        module = chassis.registry.require("backup_engine").module
        assert isinstance(module, BackupEngineModule)
        default = _planned(module)
        assert "data/users.json" in default and "data/notes.txt" in default
        assert "data/session.key" not in default and "data/owner.key" not in default
        # an own exclude list replaces the defaults, never this rule
        assert "data/session.key" not in _planned(module, exclude=["*.tmp"])
        assert "data/owner.key" not in _planned(module, exclude=["*.tmp"])
        # nor a backup of the data folder alone
        assert "session.key" not in _planned(module, source=str(project_root / "data"))
        assert "owner.key" not in _planned(module, source=str(project_root / "data"))
    finally:
        chassis.shutdown()


def test_a_finished_copy_has_no_session_secret(project_root: Path) -> None:
    _project(project_root)
    chassis = build_chassis(project_root)
    chassis.initialize()
    try:
        module = chassis.registry.require("backup_engine").module
        result = module.run_backup(module.plan(dest=str(project_root / "out")))
        assert (result.plan.target / "data" / "users.json").is_file()
        assert not (result.plan.target / "data" / "session.key").exists()
        assert not (result.plan.target / "data" / "owner.key").exists()
    finally:
        chassis.shutdown()
