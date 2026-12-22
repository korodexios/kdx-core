"""Naming alignment: config candidates, environment prefixes, and the local override layer."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from kdx_core.config.defaults import CORE_DEFAULTS
from kdx_core.config.layered import ConfigSource, LayeredConfig
from kdx_core.config.loaders import env_prefixes, normalize_env_key
from kdx_core.constants import (
    CONFIG_CANDIDATES,
    ENV_PREFIX,
    ENV_PREFIX_ALIASES,
    HOME_ENV_VARS,
    LOCAL_CONFIG_CANDIDATES,
    ROOT_MARKER_FILES,
)
from kdx_core.paths import AppPaths

PRIMARY_YAML = """
core:
  name: primary-name
  log:
    level: INFO
"""

LEGACY_YAML = """
core:
  name: legacy-name
"""

LOCAL_YAML = """
core:
  log:
    level: DEBUG
"""


def write(path: Path, text: str) -> Path:
    """Write *text* to *path* as UTF-8 and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_only_kdx_files_are_candidates() -> None:
    assert CONFIG_CANDIDATES == ("kdx.yml", "kdx.yaml", "kdx.json")
    assert LOCAL_CONFIG_CANDIDATES == ("kdx.local.yml", "kdx.local.yaml", "kdx.local.json")
    assert ".kdx-root" in ROOT_MARKER_FILES
    assert "kdx.yml" in ROOT_MARKER_FILES


def test_the_environment_prefix_is_kdx() -> None:
    assert ENV_PREFIX == "KDX"
    assert ENV_PREFIX_ALIASES == ("KDX",)
    assert CORE_DEFAULTS["core.env.prefix"] == "KDX"
    assert normalize_env_key("KDX_CORE__LOG__LEVEL") == "core.log.level"
    assert normalize_env_key("OTHER_CORE__LOG__LEVEL") is None
    assert normalize_env_key("KDX_") is None
    assert normalize_env_key("PATH") is None


def test_a_private_prefix_does_not_inherit_the_aliases() -> None:
    """core.env.prefix: MYAPP means exactly MYAPP_, never the built-in aliases."""
    assert env_prefixes("MYAPP") == ("MYAPP",)
    assert normalize_env_key("KDX_CORE__LOG__LEVEL", "MYAPP") is None
    assert normalize_env_key("MYAPP_CORE__LOG__LEVEL", "MYAPP") == "core.log.level"
    assert env_prefixes(None) == ENV_PREFIX_ALIASES


def test_chassis_discovers_kdx_yml(tmp_path: Path) -> None:
    write(tmp_path / "kdx.yml", PRIMARY_YAML)
    paths = AppPaths.discover(root=str(tmp_path), environ={})
    assert paths.config_file is not None
    assert paths.config_file.name == "kdx.yml"
    config = LayeredConfig.load(config_file=paths.config_file, env_file=None, environ={})
    assert config.get_str("core.name") == "primary-name"
    assert config.source_of("core.name") is ConfigSource.FILE


def test_another_name_is_no_candidate(tmp_path: Path) -> None:
    write(tmp_path / "kdx.yml", LEGACY_YAML)
    write(tmp_path / "other.yml", PRIMARY_YAML)  # inert: not a candidate
    paths = AppPaths.discover(root=str(tmp_path), environ={})
    assert paths.config_file is not None
    assert paths.config_file.name == "kdx.yml"


def test_local_override_layer_sits_between_file_and_env(tmp_path: Path) -> None:
    write(tmp_path / "kdx.yml", PRIMARY_YAML)
    local = write(tmp_path / "kdx.local.yml", LOCAL_YAML)
    paths = AppPaths.discover(root=str(tmp_path), environ={})
    assert paths.local_config_file == local
    config = LayeredConfig.load(
        config_file=paths.config_file,
        local_config_file=paths.local_config_file,
        env_file=None,
        environ={},
    )
    assert config.get_str("core.log.level") == "DEBUG"
    assert config.source_of("core.log.level") is ConfigSource.LOCAL
    assert "kdx.local.yml" in config.origin_of("core.log.level")
    assert config.get_str("core.name") == "primary-name"  # untouched keys keep the file value
    assert paths.as_dict()["local_config_file"] == str(local)


def test_environment_beats_the_config_file(tmp_path: Path) -> None:
    config_file = write(tmp_path / "kdx.yml", PRIMARY_YAML)
    config = LayeredConfig.load(
        config_file=config_file,
        env_file=None,
        environ={"KDX_CORE__LOG__LEVEL": "DEBUG"},
    )
    assert config.get_str("core.log.level") == "DEBUG"
    assert config.source_of("core.log.level") is ConfigSource.ENV


def test_home_environment_variable_accepts_both_prefixes(tmp_path: Path) -> None:
    write(tmp_path / "kdx.yml", PRIMARY_YAML)
    for variable in HOME_ENV_VARS:
        paths = AppPaths.discover(root=None, environ={variable: str(tmp_path)})
        assert paths.root == tmp_path
        assert paths.config_file is not None and paths.config_file.name == "kdx.yml"


def test_local_override_is_optional(tmp_path: Path) -> None:
    write(tmp_path / "kdx.yml", PRIMARY_YAML)
    paths = AppPaths.discover(root=str(tmp_path), environ={})
    assert paths.local_config_file is None
    config = LayeredConfig.load(config_file=paths.config_file, env_file=None, environ={})
    assert config.source_of("core.log.level") is ConfigSource.FILE
    assert config.source_of("core.lifecycle.tick_interval") is ConfigSource.DEFAULT


def test_local_override_file_is_a_root_marker(tmp_path: Path) -> None:
    nested = tmp_path / "project" / "src" / "app"
    write(tmp_path / "project" / "kdx.local.yml", LOCAL_YAML)
    nested.mkdir(parents=True)
    paths = AppPaths.discover(root=None, environ={"KDX_HOME": str(nested)})
    assert paths.root == nested
    discovered = AppPaths.discover(root=str(nested), environ={})
    assert discovered.root.parent.parent == tmp_path / "project"


def test_the_former_name_is_gone() -> None:
    """What still says it: the GitHub account, the author, and the history of versions."""
    root = Path(__file__).resolve().parents[1]
    former = "koro" + "dexios"
    account = re.compile(
        rf"(?:github(?:usercontent)?\.com|git@github\.com)[/:]{former}/|{former}/kdx-core"
    )
    history = {"CHANGELOG.md", "docs/ROADMAP.md"}
    listed = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.split("\n")
    found = []
    for name in filter(None, listed):
        assert former not in name.lower(), name
        path = root / name
        if name in history or not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore")
        for line in account.sub("", text).splitlines():
            if former in line.replace(former.capitalize(), ""):
                found.append(f"{name}: {line.strip()[:100]}")
    assert not found
