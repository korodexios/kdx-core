"""Everything under var/ and data/ that may carry a secret follows one rule: owner only.

Before, only users.json, session.key, the audit log, the discovery file and the TLS key were
0600; the folders were 0755, logs and module databases 0644, and a backup copy (holding
kdx.local.yml and users.json) was a 0755 folder. Now var/ and data/ are 0700, every SQLite
file with its siblings and every log file is 0600, and a backup copy is a 0700 folder.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import stat
from pathlib import Path

import pytest

from kdx_core.config.layered import LayeredConfig
from kdx_core.kernel.database import Database
from kdx_core.logging.engine import build_logger
from kdx_core.modules.backup_engine.engine import BackupSettings, build_plan, execute_plan
from kdx_core.paths import AppPaths

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX modes; Windows uses ACLs")


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture(autouse=True)
def _umask():  # type: ignore[no-untyped-def]
    old = os.umask(0o022)
    yield
    os.umask(old)


def test_runtime_and_durable_folders_are_owner_only(project_root: Path) -> None:
    (project_root / "data").mkdir(mode=0o755)  # one that existed before keeps working
    paths = AppPaths.discover(root=str(project_root), environ={})
    for directory in paths.ensure_directories():
        assert _mode(directory) == 0o700, (directory, oct(_mode(directory)))
    assert _mode(project_root / "var") == 0o700


def test_log_files_are_owner_only(project_root: Path) -> None:
    paths = AppPaths.discover(root=str(project_root), environ={})
    config = LayeredConfig.load(
        config_file=paths.config_file, environ={"KDX_CORE__LOG__FILE_ENABLED": "true"}
    )
    logger, _ = build_logger(config, paths, name="kdx-private-test")
    try:
        logger.warning("a line")
        log = paths.log_dir / "kdx.log"
        assert log.is_file() and _mode(log) == 0o600, oct(_mode(log))
    finally:
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
        logging.getLogger("kdx-private-test").handlers.clear()


def test_module_databases_and_siblings_are_owner_only(tmp_path: Path) -> None:
    path = tmp_path / "db" / "main.sqlite3"
    database = Database(path)
    with database.connect() as connection:
        connection.execute("CREATE TABLE notes (secret TEXT)")
        connection.execute("INSERT INTO notes VALUES ('s3cret')")
        reader = sqlite3.connect(path)
        reader.execute("SELECT count(*) FROM notes").fetchall()
        for item in path.parent.iterdir():
            assert _mode(item) == 0o600, (item.name, oct(_mode(item)))
        reader.close()


def test_a_backup_copy_is_an_owner_only_folder(tmp_path: Path) -> None:
    source = tmp_path / "src"
    source.mkdir()
    (source / "kdx.local.yml").write_text("core: {}\n", encoding="utf-8")
    result = execute_plan(build_plan(BackupSettings(source=source, dest=tmp_path / "out")))
    assert _mode(result.plan.target) == 0o700, oct(_mode(result.plan.target))
