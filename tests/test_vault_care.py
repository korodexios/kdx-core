"""The vault, its key and the local layer keep what they hold when things go wrong at once."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from kdx_core.cli.entry import main
from kdx_core.config.editor import EditPlan, write_local
from kdx_core.config.layered import LayeredConfig
from kdx_core.kernel.queue import JobQueue
from kdx_core.paths import AppPaths
from kdx_core.security import keystore
from kdx_core.security.age import new_identity, read_identity, recipient_text
from kdx_core.security.backup_key import backup_recipient, key_files, show_key
from kdx_core.security.keystore import KeyStoreError, key_dir, locate, project_key_name
from kdx_core.security.queue_seal import queue_sealer
from kdx_core.security.sealing import clear_secrets, seal_local, unseal_local
from kdx_core.security.vault import Vault, VaultError, sealed_layer

posix = pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
unprivileged = pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads every file"
)
TOKEN, SECRET = "core.ipc.token", "modules.webhooks.secret"


def kdx(root: Path, *args: str) -> int:
    return main(["--home", str(root), "--no-log-file", "--no-color", *args])


@pytest.fixture
def file_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keystore, "choose", lambda wanted="auto": "file")
    keystore.forget()


def together(root: Path, code: str, count: int) -> list[str]:
    """Run *code* in *count* processes that start at the same moment; return their outputs."""
    script = (
        "import sys\nfrom pathlib import Path\nfrom kdx_core.security import keystore\n"
        "from kdx_core.cli.entry import main\nfrom kdx_core.config.layered import LayeredConfig\n"
        "from kdx_core.security.backup_key import backup_recipient\n"
        "keystore.choose = lambda wanted='auto': 'file'\n"
        "root, me = Path(sys.argv[1]), int(sys.argv[2])\nprint('ready', flush=True)\n"
        "sys.stdin.readline()\n" + code
    )
    children = [
        subprocess.Popen(
            [sys.executable, "-c", script, str(root), str(number)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for number in range(count)
    ]
    for child in children:
        assert child.stdout is not None and child.stdout.readline() == "ready\n"
    for child in children:
        assert child.stdin is not None
        child.stdin.write("go\n")
        child.stdin.flush()
    return [child.communicate(timeout=60)[0] for child in children]


def test_secrets_set_at_the_same_time_are_all_there(project_root: Path, file_store: None) -> None:
    keys = [TOKEN, SECRET, "modules.webhooks.targets"]
    code = f"sys.exit(main(['--home', str(root), 'config', 'set', {keys}[me], f'value-{{me}}']))"
    for _ in range(3):
        together(project_root, code, 3)
        keystore.forget()
        values = Vault(project_root / "kdx.local.vault").values()
        assert sorted(values) == sorted(keys)
        (project_root / "kdx.local.vault").unlink()
        for file in key_dir().iterdir():
            file.unlink()


def test_two_first_backups_use_one_key_pair(project_root: Path) -> None:
    code = (
        "config = LayeredConfig(file_values={'core.security.level': 'strict'})\n"
        "print(backup_recipient(config, root))"
    )
    for _ in range(4):
        said = {text.strip() for text in together(project_root, code, 3)}
        shown = show_key(project_root)
        assert shown is not None and said == {shown["recipient"]}
        for file in key_files(project_root):
            file.unlink(missing_ok=True)


def test_an_identity_without_its_recipient_is_kept(project_root: Path) -> None:
    strict = LayeredConfig(file_values={"core.security.level": "strict"})
    recipient = backup_recipient(strict, project_root)
    public, identity, _ = key_files(project_root)
    before = identity.read_bytes()
    public.unlink()
    assert backup_recipient(strict, project_root) == recipient
    assert identity.read_bytes() == before
    assert recipient_text(read_identity(before.decode())) == recipient


def test_a_recipient_of_another_key_is_replaced(project_root: Path) -> None:
    strict = LayeredConfig(file_values={"core.security.level": "strict"})
    recipient = backup_recipient(strict, project_root)
    public, identity, _ = key_files(project_root)
    other = recipient_text(new_identity())
    public.write_text(other + "\n", encoding="utf-8")
    assert backup_recipient(strict, project_root) == recipient
    assert public.read_text(encoding="utf-8").strip() == recipient
    public.write_text(other + "\n", encoding="utf-8")
    identity.unlink()  # kept elsewhere on purpose: the recipient alone is enough for a backup
    assert backup_recipient(strict, project_root) == other


def test_a_queued_secret_makes_no_key_over_a_lost_one(project_root: Path, file_store: None) -> None:
    vault = Vault(project_root / "kdx.local.vault")
    vault.put({SECRET: "old"})
    key = key_dir() / f"{project_key_name(project_root)}.key"
    away = key.rename(key.with_suffix(".away"))
    keystore.forget()
    strict = LayeredConfig(file_values={"core.security.level": "strict"})
    sealer = queue_sealer(strict, AppPaths(root=project_root))
    assert sealer is not None
    with pytest.raises(KeyStoreError, match="no master key"):
        sealer.seal({"password": "x"})
    assert locate(project_key_name(project_root)) is None
    away.rename(key)
    assert sealer.open(sealer.seal({"password": "x"})) == {"password": "x"}
    assert vault.values() == {SECRET: "old"}


def test_a_task_sealed_with_a_lost_key_keeps_a_new_one_away(
    project_root: Path, file_store: None
) -> None:
    strict = LayeredConfig(file_values={"core.security.level": "strict"})
    queue = JobQueue(project_root / "queue.sqlite3")
    queue.sealer = queue_sealer(strict, AppPaths(root=project_root), queue)
    waiting = queue.submit("mail", {"to": [{"password": "old"}]})
    key = key_dir() / f"{project_key_name(project_root)}.key"
    away = key.rename(key.with_suffix(".away"))
    keystore.forget()
    with pytest.raises(KeyStoreError, match="no master key"):
        queue.submit("mail", {"password": "new"})
    assert not key.exists() and queue.submit("mail", {"plain": 1}).id
    queue.cancel(waiting.id)
    queue.submit("mail", {"password": "new"})
    assert key.exists() and away.exists()


def test_unsealing_a_declared_secret_keeps_the_file_private(
    project_root: Path, file_store: None
) -> None:
    Vault(project_root / "kdx.local.vault").put({"modules.gone.address": "https://u:p@h/x"})
    local = project_root / "kdx.local.yml"
    assert unseal_local(local) == ["modules.gone.address"]
    assert os.name == "nt" or local.stat().st_mode & 0o077 == 0


def test_a_new_identity_asks_for_its_phrase_again(project_root: Path) -> None:
    strict = LayeredConfig(file_values={"core.security.level": "strict"})
    backup_recipient(strict, project_root)
    show_key(project_root)
    public, identity, shown = key_files(project_root)
    assert shown.exists()
    public.unlink()
    identity.unlink()
    backup_recipient(strict, project_root)
    assert not shown.exists()


def test_a_lost_key_is_not_papered_over(project_root: Path, file_store: None) -> None:
    vault = Vault(project_root / "kdx.local.vault")
    vault.put({SECRET: "old"})
    key = key_dir() / f"{project_key_name(project_root)}.key"
    away = key.rename(key.with_suffix(".away"))
    keystore.forget()
    before = vault.path.read_bytes()
    with pytest.raises(VaultError, match="missing"):
        vault.put({TOKEN: "new"})
    assert kdx(project_root, "config", "set", TOKEN, "new-value-1234") != 0
    assert vault.path.read_bytes() == before and not key.exists()
    away.rename(key)
    keystore.forget()
    assert vault.values() == {SECRET: "old"}


def test_one_bad_entry_does_not_take_the_others_with_it(
    project_root: Path, file_store: None
) -> None:
    vault = Vault(project_root / "kdx.local.vault")
    vault.put({SECRET: "good", TOKEN: "bad"})
    document = json.loads(vault.path.read_text(encoding="utf-8"))
    document["entries"][TOKEN] = document["entries"][SECRET]
    vault.path.write_text(json.dumps(document), encoding="utf-8")
    merged, problem = sealed_layer({}, project_root / "kdx.yml")
    assert merged == {SECRET: "good"}
    assert TOKEN in problem and SECRET not in problem
    vault.put({TOKEN: "again"})  # setting it anew is the way out
    assert vault.values() == {SECRET: "good", TOKEN: "again"}


@posix
@unprivileged
@pytest.mark.parametrize("broken", ["mode", "folder", "closed", "nested", "name"])
def test_a_key_or_vault_nobody_can_read_stops_no_command(
    project_root: Path, file_store: None, broken: str, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = Vault(project_root / "kdx.local.vault")
    vault.put({SECRET: "x"})
    key = key_dir() / f"{project_key_name(project_root)}.key"
    keystore.forget()
    if broken == "mode":
        key.chmod(0)
    elif broken == "folder":
        key.unlink()
        key.mkdir()
    elif broken == "closed":
        key.parent.chmod(0)
    elif broken == "nested":
        vault.path.write_text("[" * 100_000, encoding="utf-8")
    else:
        vault.path.write_text(json.dumps({"key": "../../x", "entries": {"a": "b"}}))
    try:
        assert kdx(project_root, "status") in (0, 1)
        kdx(project_root, "doctor")
        said = capsys.readouterr()
        assert "unexpected" not in said.out + said.err
        assert "kdx.local.vault" in said.out
        assert kdx(project_root, "secrets", "list") in (0, 1)
        assert "unexpected" not in capsys.readouterr().err
    finally:
        key.parent.chmod(0o700)


def test_a_key_name_is_a_name() -> None:
    with pytest.raises(KeyStoreError):
        locate("../../etc/passwd")


@posix
def test_a_clear_text_secret_makes_the_local_file_private(project_root: Path) -> None:
    local = project_root / "kdx.local.yml"
    write_local(local, EditPlan({"core.log.level": "INFO"}, (), {}))
    local.chmod(0o644)
    write_local(local, EditPlan({"core.log.level": "DEBUG"}, (), {}))
    assert local.stat().st_mode & 0o777 == 0o644  # nothing to hide: the mode stays
    write_local(local, EditPlan({TOKEN: "abc"}, (), {}))
    assert local.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "text",
    [
        "core: {ipc.token: abc}\n",
        "core.ipc.token: abc\n",
        "core.ipc: {token: abc}\n",
        "core: {ipc: {token: abc}}\ncore.ipc.token: abc\n",
    ],
)
def test_every_spelling_of_a_secret_is_sealed(
    project_root: Path, file_store: None, text: str
) -> None:
    local = project_root / "kdx.local.yml"
    local.write_text("core.log.level: INFO\n" + text, encoding="utf-8")
    assert seal_local(local) == [TOKEN]
    assert yaml.safe_load(local.read_text(encoding="utf-8")) == {"core.log.level": "INFO"}
    assert Vault(project_root / "kdx.local.vault").values() == {TOKEN: "abc"}


def test_setting_a_key_replaces_every_spelling(project_root: Path) -> None:
    local = project_root / "kdx.local.yml"
    local.write_text("core: {log.level: INFO, log: {json: true}}\n", encoding="utf-8")
    write_local(local, EditPlan({"core.log.level": "DEBUG"}, (), {}))
    written = yaml.safe_load(local.read_text(encoding="utf-8"))
    assert written == {"core": {"log": {"json": True, "level": "DEBUG"}}}


def test_a_refused_change_changes_nothing(project_root: Path, file_store: None) -> None:
    (project_root / "kdx.local.json").write_text("{}", encoding="utf-8")  # no YAML to edit
    assert kdx(project_root, "config", "set", SECRET, "value-1234") == 2
    assert not (project_root / "kdx.local.vault").exists()


def test_secrets_in_a_json_layer_are_named_not_overlooked(
    project_root: Path, file_store: None
) -> None:
    local = project_root / "kdx.local.json"
    local.write_text(json.dumps({"core": {"ipc": {"token": "abc"}}}), encoding="utf-8")
    assert clear_secrets(local) == {TOKEN: "abc"}
    with pytest.raises(ValueError, match="not YAML"):
        seal_local(local)
    assert not (project_root / "kdx.local.vault").exists()


@pytest.mark.parametrize(
    "args", [("unset", "core.security.level"), ("set", "core.security.level", "Standard")]
)
def test_leaving_basic_seals_the_secrets(
    project_root: Path, file_store: None, args: tuple[str, ...]
) -> None:
    assert kdx(project_root, "config", "set", "core.security.level", "basic") == 0
    local = project_root / "kdx.local.yml"
    write_local(local, EditPlan({TOKEN: "abcdefgh"}, (), {}))
    assert kdx(project_root, "config", *args) == 0
    assert "abcdefgh" not in local.read_text(encoding="utf-8")
    assert Vault(project_root / "kdx.local.vault").values() == {TOKEN: "abcdefgh"}


def test_a_value_comes_from_a_pipe_or_a_hidden_prompt(
    project_root: Path,
    file_store: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vault = Vault(project_root / "kdx.local.vault")
    monkeypatch.setattr("sys.stdin", io.StringIO("from a pipe\n"))
    assert kdx(project_root, "config", "set", SECRET, "--stdin") == 0
    assert vault.values() == {SECRET: "from a pipe"}
    said = capsys.readouterr().out
    assert "from a pipe" not in said and "kdx.local.vault" in said
    monkeypatch.setattr("sys.stdin", io.StringIO("x\n"))
    assert kdx(project_root, "config", "set", SECRET) == 2  # a pipe nobody announced
    assert kdx(project_root, "config", "set", SECRET, "y", "--stdin") == 2

    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr("sys.stdin", Terminal())
    monkeypatch.setattr("getpass.getpass", lambda prompt: "typed unseen")
    assert kdx(project_root, "config", "set", SECRET) == 0
    assert vault.values() == {SECRET: "typed unseen"}


def test_a_config_error_never_quotes_the_line(project_root: Path) -> None:
    from kdx_core.config.loaders import load_config_file, parse_dotenv_pairs
    from kdx_core.exceptions import ConfigFileError

    for text in (
        "secret: VIEWER: CANREAD\n",
        "a: *CANREAD\n",
        "a: 'CANREAD\nb: [\n",
        "a: !CANREAD x\n",
    ):
        file = project_root / "bad.yml"
        file.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigFileError) as caught:
            load_config_file(file)
        assert "CANREAD" not in str(caught.value) and "line " in str(caught.value), text
    env = project_root / ".env"
    for text in ("CANREAD\n", "CAN READ=x\n"):
        env.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigFileError) as caught:
            parse_dotenv_pairs(env)
        assert "CAN" not in str(caught.value) and ".env:1" in str(caught.value)


def test_a_restore_takes_its_phrase_from_a_pipe(
    project_root: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kdx_core.security.age import encrypt_file, phrase_of

    secret, copy = new_identity(), tmp_path_factory.mktemp("copy")
    encrypt_file(project_root / "kdx.yml", copy / "kdx.yml.age", recipient_text(secret))
    target = tmp_path_factory.mktemp("out") / "new"
    monkeypatch.setattr("sys.stdin", io.StringIO(phrase_of(secret) + "\n"))
    args: list[Any] = ["backup", "restore", str(copy), str(target)]
    assert kdx(project_root, *args, "--key", str(copy / "missing")) == 1
    assert kdx(project_root, *args, "--phrase", "-") == 0
    assert (target / "kdx.yml").read_bytes() == (project_root / "kdx.yml").read_bytes()
