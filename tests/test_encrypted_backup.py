"""At strict every backed-up file is encrypted to an age key pair; restore needs the key.

The machine keeps only what it needs to encrypt (the public key); the identity sits in
~/.config/kdx and is also the recovery phrase 'kdx backup key' shows, so a lost machine is
restored from paper: 'kdx backup restore COPY DEST --phrase "..."'. The files are standard
age files: 'age -d -i KEYFILE' opens each of them.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.modules.backup_engine.marker import SEALED_MARKER

from .test_ipc import base_args

NOTE = b"TOP SECRET NOTE " * 5000  # > one 64 KiB age chunk
AGE = Path(os.path.expanduser("~/.local/opt/age/age"))


def _kdx(project_root: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    capsys.readouterr()
    code = main([*base_args(project_root), *argv])
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _backup(project_root: Path, capsys: pytest.CaptureFixture[str], dest: Path) -> Path:
    code, out = _kdx(project_root, capsys, "backup", "run", "--dest", str(dest), "--yes")
    assert code == 0, out
    (copy,) = [path for path in dest.iterdir() if path.is_dir()]
    return copy


def _data(project_root: Path) -> Path:
    folder = project_root / "notes"
    folder.mkdir(exist_ok=True)
    (folder / "plan.txt").write_bytes(NOTE)
    (folder / "empty.txt").write_bytes(b"")
    return folder


def test_strict_encrypts_and_restores_by_key_and_by_phrase(
    project_root: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    (project_root / "kdx.local.yml").write_text(
        "core:\n  security:\n    level: strict\n", encoding="utf-8"
    )
    _data(project_root)
    copy = _backup(project_root, capsys, tmp_path / "backups")
    stored = [path for path in copy.rglob("*") if path.is_file() and path.name != SEALED_MARKER]
    assert stored and all(path.name.endswith(".age") for path in stored)
    assert all(b"TOP SECRET" not in path.read_bytes() for path in stored)
    code, out = _kdx(project_root, capsys, "backup", "key")
    assert code == 0
    phrase = next(line.split()[-1] for line in out.splitlines() if "phrase" in line)
    key_file = next(Path(word) for word in out.split() if word.endswith(".backup.key"))
    for how, value in (("--phrase", phrase), ("--key", str(key_file))):
        target = tmp_path / f"restored{how}"
        code, out = _kdx(
            project_root, capsys, "backup", "restore", str(copy), str(target), how, value
        )
        assert code == 0, out
        assert (target / "notes" / "plan.txt").read_bytes() == NOTE
        assert (target / "notes" / "empty.txt").read_bytes() == b""
    typo = phrase[:-1] + ("1" if phrase[-1] == "0" else "0")  # always a different last letter
    code, out = _kdx(
        project_root,
        capsys,
        "backup",
        "restore",
        str(copy),
        str(tmp_path / "bad"),
        "--phrase",
        typo,
    )
    assert code != 0 and "typo" in out
    if AGE.exists():
        opened = subprocess.run(
            [str(AGE), "-d", "-i", str(key_file), str(copy / "notes" / "plan.txt.age")],
            capture_output=True,
            check=False,
        )
        assert opened.returncode == 0 and opened.stdout == NOTE


def test_standard_keeps_plain_copies(
    project_root: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    _data(project_root)
    copy = _backup(project_root, capsys, tmp_path / "backups")
    assert (copy / "notes" / "plan.txt").read_bytes() == NOTE
    target = tmp_path / "restored"
    code, out = _kdx(project_root, capsys, "backup", "restore", str(copy), str(target))
    assert code == 0, out
    assert (target / "notes" / "plan.txt").read_bytes() == NOTE
    code, out = _kdx(project_root, capsys, "backup", "restore", str(copy), str(target))
    assert code != 0 and "not empty" in out
    shutil.rmtree(target)


def test_doctor_asks_for_the_phrase_until_it_was_shown(
    project_root: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    (project_root / "kdx.local.yml").write_text(
        "core:\n  security:\n    level: strict\n", encoding="utf-8"
    )
    _data(project_root)
    _backup(project_root, capsys, tmp_path / "backups")
    assert "kdx backup key" in _kdx(project_root, capsys, "doctor")[1]
    _kdx(project_root, capsys, "backup", "key")
    assert "kdx backup key" not in _kdx(project_root, capsys, "doctor")[1]
