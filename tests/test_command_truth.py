"""What a command prints and returns is what happened: --json, exit codes, bad input, names."""

from __future__ import annotations

import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kdx_core.cli import entry, jobs, reader
from kdx_core.cli.entry import main
from kdx_core.cli.init_project import ProjectError, project_from_inputs, validate_project_name
from kdx_core.cli.json_answer import ANSWER, parted
from kdx_core.cli.locale_write import may_write, save
from kdx_core.cli.project_name import RESERVED_NAMES
from kdx_core.cli.rpc_exit import render_remote_reply
from kdx_core.cli.scaffold import ScaffoldError, Surroundings, module_command, scaffold_module
from kdx_core.cli.seeded_lines import LINE_LENGTH, described, width
from kdx_core.cli.wizard import RootWizard
from kdx_core.config.layered import coerce_float
from kdx_core.exceptions import ConfigurationError
from kdx_core.kernel import prompts
from kdx_core.kernel.cli_contract import CliArgument, CliCommand
from kdx_core.kernel.ipc_client import IpcDiscovery, IpcError
from kdx_core.kernel.rpc_output import CUT_MARK
from kdx_core.kernel.users import UserStore
from kdx_core.paths import AppPaths, discover_root
from kdx_core.version import __version__

from .test_ipc import base_args
from .test_wizard import FakeContext, make_ux

ROOT = Path(__file__).resolve().parent.parent
Out = pytest.CaptureFixture[str]


def _module(folder: Path, name: str, *, body: str = "", depends: str = "[]") -> None:
    package = folder / name
    package.mkdir(parents=True, exist_ok=True)
    (package / "kdx_module.toml").write_text(
        f'[module]\nname = "{name}"\nversion = "0.1.0"\n'
        f'entrypoint = "Demo"\ndepends_on = {depends}\n',
        encoding="utf-8",
    )
    (package / "__init__.py").write_text(
        "from kdx_core.kernel.contract import Module\n\n\n"
        f'class Demo(Module):\n    name = "{name}"\n    description = "d"\n'
        f'    version = "0.1.0"\n{body}',
        encoding="utf-8",
    )


def _users(root: Path) -> UserStore:
    paths = AppPaths.discover(root=str(root), environ={})
    return UserStore(paths.durable_dir / "users.json")


def _args(root: Path) -> list[str]:
    return [*base_args(root), "--modules-dir", str(root / "extra")]


def _states(root: Path, capsys: Out) -> tuple[int, dict[str, Any]]:
    capsys.readouterr()
    code = main([*_args(root), "doctor", "--json"])
    report = json.loads(capsys.readouterr().out)
    return code, {row["name"]: row for row in report["modules"]["modules"]} | {"report": report}


# -- modules that cannot run ---------------------------------------------------------


@pytest.mark.parametrize("depends", ['["nosuch"]', '["alpha"]'])
def test_a_module_without_its_dependency_does_not_start(
    project_root: Path, capsys: Out, depends: str
) -> None:
    """Unknown, or a cycle (alpha needs itself): reported, not started, exit 1."""
    _module(project_root / "extra", "alpha", depends=depends)
    code, rows = _states(project_root, capsys)
    assert code == 1
    assert rows["alpha"]["state"] == "failed" and "depends on" in rows["alpha"]["error"]
    checks = rows["report"]["diagnostics"]["checks"]
    assert [c for c in checks if c["name"] == "depends-on" and c["severity"] == "error"]


def test_a_failed_dependency_holds_its_dependents_back(project_root: Path, capsys: Out) -> None:
    bad = "\n    def init(self, context):\n        raise RuntimeError('boom')\n"
    _module(project_root / "extra", "base", body=bad)
    _module(project_root / "extra", "user", depends='["base"]')
    _module(project_root / "extra", "free")
    _code, rows = _states(project_root, capsys)
    assert rows["base"]["error"] == "boom"
    assert rows["user"]["state"] == "failed" and "'base'" in rows["user"]["error"]
    assert rows["free"]["state"] == "initialized"


def test_the_strict_gate_covers_dependencies_and_duplicates(
    project_root: Path, capsys: Out, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KDX_CORE__MODULES__STRICT_DISCOVERY", "true")
    _module(project_root / "extra", "alpha", depends='["nosuch"]')
    assert main([*_args(project_root), "run", "--once"]) == 3
    assert "nosuch" in capsys.readouterr().err
    _module(project_root / "extra", "alpha")
    assert main([*_args(project_root), "run", "--once"]) == 0
    copy = project_root / "extra" / "copy"
    copy.mkdir()
    for item in (project_root / "extra" / "alpha").glob("*.*"):
        (copy / item.name).write_text(item.read_text(encoding="utf-8"), encoding="utf-8")
    assert main([*_args(project_root), "run", "--once"]) == 3


def test_a_module_that_exits_at_import_ends_only_itself(project_root: Path, capsys: Out) -> None:
    _module(project_root / "extra", "good")
    _module(project_root / "extra", "script")
    (project_root / "extra" / "script" / "__init__.py").write_text(
        "raise SystemExit(0)\n", encoding="utf-8"
    )
    assert main([*_args(project_root), "modules", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert "good" in json.dumps(listed) and [f for f in listed["failures"] if "script" in str(f)]


# -- --json ----------------------------------------------------------------------------


def test_a_failure_with_json_is_json(project_root: Path, capsys: Out) -> None:
    for argv in (
        ["txn", "show", "nosuch", "--json"],
        ["modules", "show", "nosuch", "--json"],
        ["jobs", "list", "--json"],
        ["limiter", "clear", "a/b", "--json"],
        ["proposal", "show", "zzz", "--json"],
        ["--remote", "heartbeat", "status", "--json"],
        ["--config", "nosuch.yml", "status", "--json"],
    ):
        code = main([*base_args(project_root), *argv])
        captured = capsys.readouterr()
        answer = json.loads(captured.out)
        assert code != 0 and answer["ok"] is False and answer["error"], argv
        assert argv[0] != "proposal" or "zzz" in answer["error"]


def test_a_wrong_global_option_with_json_is_json(project_root: Path, capsys: Out) -> None:
    assert main([*base_args(project_root), "status", "--ipc-port", "abc", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["ok"] is False
    assert main(["--version", "--json"]) == 0
    assert '"ok"' not in capsys.readouterr().out


def test_a_refusal_inside_the_daemon_with_json_is_json(capsys: Out) -> None:
    said = "[!] unknown theme 'zzz'\n"
    reply = {"ok": True, "result": {"output": said, "path": "ui theme set", "exit_code": 2}}
    assert render_remote_reply(200, reply, "ui theme set", ["zzz", "--json"]) == 2
    shown = capsys.readouterr()
    assert shown.out == "" and "zzz" in shown.err
    assert parted('[i] one\n{\n "a": 1\n}\n[2] two\n{"b": 2}\n[3]\nend') == (
        ["[i] one", "[2] two", "end"],
        '{\n "a": 1\n}\n{"b": 2}\n[3]',
    )
    assert parted(' "hello"\n') == ([], '"hello"')
    cut = {"ok": True, "result": {"output": f"[\n 1,\n{CUT_MARK} 9 more", "exit_code": 0}}
    assert render_remote_reply(200, cut, "queue list", ["--json"]) == 1
    assert capsys.readouterr().out == ""


def test_a_module_that_prints_its_json_itself_owes_nothing() -> None:
    ANSWER.begin(True)
    assert ANSWER.missing(ANSWER.returned(4)) is None
    ANSWER.begin(True)
    assert ANSWER.missing(2) is not None


def test_a_feed_that_ends_before_an_event_prints_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: Out
) -> None:
    feed: Any = SimpleNamespace(events=lambda _path: iter(()), base_url=lambda: "")
    monkeypatch.setattr(jobs, "connect", lambda _request: feed)
    quiet = SimpleNamespace(shutdown_requested=False, signal_number=None)
    monkeypatch.setattr(jobs, "_signals", lambda _request: quiet)
    request: Any = SimpleNamespace(option=lambda _name: None, flag=lambda name: name == "as_json")
    ANSWER.begin(True)
    assert jobs._events(request) == 0
    assert ANSWER.missing(0) is None and capsys.readouterr().out == ""


def test_a_broken_configuration_with_json_is_json(project_root: Path, capsys: Out) -> None:
    (project_root / "kdx.yml").write_text("core: [\n", encoding="utf-8")
    assert main([*base_args(project_root), "status", "--json"]) == 3
    answer = json.loads(capsys.readouterr().out)
    assert answer["ok"] is False and "kdx.yml" in answer["error"]
    assert main([*base_args(project_root), "--remote", "status", "--json"]) == 3
    assert "kdx.yml" in json.loads(capsys.readouterr().out)["error"]


def test_help_with_json_stays_help(project_root: Path, capsys: Out) -> None:
    assert main([*base_args(project_root), "status", "--json", "--help"]) == 0
    shown = capsys.readouterr().out
    assert shown.startswith("usage:") and '"ok"' not in shown


def test_ctrl_d_at_a_password_ends_the_command(monkeypatch: pytest.MonkeyPatch) -> None:
    def ends(_prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr(prompts.getpass, "getpass", ends)
    with pytest.raises(KeyboardInterrupt):
        prompts.ask_hidden("Password: ")


def test_an_odd_job_id_is_quoted(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def call(_discovery: Any, route: str, **_more: Any) -> Any:
        asked.append(route)
        return None

    monkeypatch.setattr(jobs, "_call", call)
    monkeypatch.setattr(jobs, "connect", lambda _request: object())
    options: dict[str, Any] = {"job_id": "../x y&a=b"}
    request: Any = SimpleNamespace(option=options.get, flag=lambda _name: False)
    jobs._show(request)
    assert asked == [f"{jobs.JOBS_PATH}?id=..%2Fx%20y%26a%3Db"]


def test_reload_without_a_daemon_answers_json_and_stays_0(project_root: Path, capsys: Out) -> None:
    assert main([*base_args(project_root), "reload", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_a_module_may_print_its_json_with_plain_write_line(project_root: Path, capsys: Out) -> None:
    assert main([*base_args(project_root), "heartbeat", "status", "--json"]) == 0
    assert isinstance(json.loads(capsys.readouterr().out), dict)


def test_events_print_one_json_object_per_line(
    monkeypatch: pytest.MonkeyPatch, capsys: Out
) -> None:
    feed = [{"name": "a.b", "payload": {"x": 1}}, {"name": "a.c", "payload": {}}]
    daemon = SimpleNamespace(events=lambda _path: iter(feed), base_url=lambda: "http://x")
    monkeypatch.setattr(jobs, "connect", lambda _request: daemon)
    quiet = SimpleNamespace(shutdown_requested=False, signal_number=None)
    monkeypatch.setattr(jobs, "_signals", lambda _request: quiet)
    monkeypatch.setattr(jobs, "until_stopped", lambda events, _signals: events)
    monkeypatch.setattr(jobs, "stop_code", lambda _signals: 0)
    options: dict[str, Any] = {"pattern": "a.*", "as_json": True}
    request: Any = SimpleNamespace(option=options.get, flag=lambda name: bool(options.get(name)))
    assert jobs._events(request) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [json.loads(line)["name"] for line in lines] == ["a.b", "a.c"]


@pytest.mark.posix
def test_a_reader_that_leaves_is_no_error(project_root: Path) -> None:
    command = [sys.executable, "-m", "kdx_core", *base_args(project_root), "config", "schema"]
    read, write = os.pipe()
    os.close(read)
    done = subprocess.run(command, stdout=write, stderr=subprocess.PIPE, timeout=60, check=False)
    os.close(write)
    assert done.returncode == reader.PIPE_CLOSED and b"BrokenPipe" not in done.stderr


# -- a clear answer to bad input ---------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["status", "--target", "a b"],
        ["audit", "--lines", "9" * 30],
        ["limiter", "clear", ""],
        ["limiter", "clear", "../x"],
        ["limiter", "cooldown", "demo", "--hours", "1e300"],
        ["queue", "submit", ""],
        ["queue", "submit", "k", "--max-attempts", "9" * 30],
        ["backup", "run", "--source", ".", "--dest", "FILE/x"],
        ["db", "show", "broken"],
        ["daemon", "config", "set", "core.locale", "["],
        ["init", "demo", "--path", "FILE"],
        ["init", "x" * 300],
        ["service", "install", "--service", "../x", "--print"],
        ["ui", "theme", "show", "nosuch"],
    ],
)
def test_bad_input_is_named_not_unexpected(
    project_root: Path, tmp_path: Path, capsys: Out, argv: list[str]
) -> None:
    (tmp_path / "file.txt").write_text("x", encoding="utf-8")
    databases = project_root / "data" / "db"
    databases.mkdir(parents=True)
    (databases / "broken.sqlite3").write_bytes(b"no database at all" * 100)
    given = [item.replace("FILE", str(tmp_path / "file.txt")) for item in argv]
    code = main([*base_args(project_root), "--yes", *given])
    said = capsys.readouterr()
    assert code in (1, 2), said
    assert ("unexpected" not in said.err + said.out and "[!]" in said.err + said.out) or code == 2


def test_an_address_with_a_space_is_refused() -> None:
    with pytest.raises(IpcError, match="not an address"):
        IpcDiscovery.remote("my host")


@pytest.mark.parametrize("value", ["nan", "inf", float("inf"), "-inf", 10**400])
def test_a_number_setting_is_finite(value: Any) -> None:
    with pytest.raises(ConfigurationError):
        coerce_float(value, key="core.ipc.timeout", source="test")


def test_a_huge_grace_is_refused_before_the_token_changes(project_root: Path, capsys: Out) -> None:
    store = _users(project_root)
    token = store.add("ann", "admin")
    args = base_args(project_root)
    assert main([*args, "users", "rotate", "ann", "--grace", "100000000d"]) == 1
    assert store.authenticate(token) is not None
    assert main([*args, "users", "list"]) == 0


def test_a_modules_option_is_not_the_global_modules_dir(
    project_root: Path, capsys: Out, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(project_root)
    _module(project_root / "backup_engine", "planted")
    assert main([*base_args(project_root), "config", "schema", "--module", "backup_engine"]) == 0
    assert "planted" not in "".join(capsys.readouterr())
    before = entry.build_bootstrap_parser().parse_known_args(["config", "--module", "x"])[0]
    assert not getattr(before, "modules_dir", None), (
        "read as --modules-dir: code in the folder ./x would run"
    )


# -- access that is lost ------------------------------------------------------------------


def test_losing_the_last_admin_is_said(project_root: Path, capsys: Out) -> None:
    store = _users(project_root)
    for name in ("ann", "bob"):
        store.add(name, "admin")
    args = base_args(project_root)
    assert main([*args, "users", "remove", "ann"]) == 0
    assert "no admin is left" not in capsys.readouterr().out
    assert main([*args, "users", "role", "bob", "viewer"]) == 0
    assert "no admin is left" in capsys.readouterr().out


def test_reload_and_rpc_reach_a_target(project_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A remote daemon has no pid on this machine; that never meant 'not running'."""
    asked: list[str] = []

    def answer(self: IpcDiscovery, route: str = "", **_kw: Any) -> tuple[int, Any]:
        asked.append(route)
        return 200, {"ok": True, "exit_code": 0, "output": ""}

    monkeypatch.setattr(IpcDiscovery, "request", answer)
    monkeypatch.setattr(IpcDiscovery, "call", lambda self, *_a, **_k: answer(self, "rpc"))
    target = ["--target", "192.0.2.7:8420"]
    main([*base_args(project_root), "reload", *target])
    main([*base_args(project_root), "rpc", "version", *target])
    assert len(asked) == 2


# -- names -----------------------------------------------------------------------------------


def test_no_project_is_called_like_a_package_it_installs() -> None:
    lock = tomllib.loads((Path(__file__).parents[1] / "uv.lock").read_text(encoding="utf-8"))
    needed = {str(item["name"]).replace("-", "_") for item in lock["package"]}
    assert needed <= RESERVED_NAMES, needed - RESERVED_NAMES


def test_a_module_is_not_called_like_a_word_of_python(tmp_path: Path) -> None:
    with pytest.raises(ScaffoldError, match="word of Python"):
        scaffold_module(tmp_path, "class")


def test_a_title_of_wide_and_narrow_words_fits() -> None:
    title = "\u6e2c\u8a66\u6e2c\u8a66 " * 10 + "word " * 20 + "e\u0301" * 90 + '"' * 60
    lines = described(title).splitlines()
    assert len(lines) > 3 and max(map(width, lines)) <= LINE_LENGTH
    assert "".join(json.loads(line) for line in lines[1:-1]) == title


@pytest.mark.parametrize("length", [28, 32, 33, 40])
def test_a_long_name_or_title_seeds_lines_that_fit(tmp_path: Path, length: int) -> None:
    ruff = shutil.which("ruff", path=str(Path(sys.executable).parent)) or shutil.which("ruff")
    if ruff is None:
        pytest.skip("ruff is not installed")
    name = ("ab_" * 20)[: length - 1] + "c"
    for number, title in enumerate(
        ["", "word " * (length // 2) + "end", "word " * 50 + "end", "\u6e2c" * 44, "\u6e2c" * 150]
    ):
        scaffold_module(tmp_path / str(number), name, title=title)
    width = ["--isolated", "--line-length", "100", str(tmp_path)]
    for args in (["check", "--select", "E,F,I"], ["format", "--check"]):
        done = subprocess.run([ruff, *args, *width], capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stdout + done.stderr


def test_the_command_of_a_switched_off_module_stays_its_own(project_root: Path) -> None:
    folder = project_root / "modules"
    (project_root / "kdx.yml").write_text(
        "core: {modules: {extra_paths: [modules], disabled: [order_items]}}\n", encoding="utf-8"
    )
    scaffold_module(folder, "order_items")
    args = [*base_args(project_root), "module", "new", "order_zeta", "--path", str(folder)]
    assert main(args) == 0
    assert 'name="order-zeta"' in (folder / "order_zeta" / "module.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "name", ["class", "import", "test", "json", "stat", "rich", "a-", "x" * 80]
)
def test_a_project_name_must_be_importable(name: str) -> None:
    assert not validate_project_name(name).ok
    with pytest.raises(ProjectError):
        project_from_inputs(name)


def test_init_works_in_the_empty_folder_it_was_called_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["--no-color", "--yes", "init", "demo_app", "--path", "."]) == 0
    assert (tmp_path / "pyproject.toml").is_file()
    assert main(["--no-color", "--yes", "init", "other", "--path", "."]) == 1


def test_an_unknown_ecosystem_is_refused(tmp_path: Path) -> None:
    argv = ["--home", str(tmp_path), "--yes", "init", "demo", "--ecosystem", "cobol"]
    assert main([*argv, "--path", str(tmp_path / "new")]) != 0
    assert not (tmp_path / "new").exists()


def test_a_new_module_gets_a_command_nobody_has(tmp_path: Path) -> None:
    assert module_command("report_daily", set()) == "report"
    assert module_command("report_daily", {"report"}) == "report-daily"
    with pytest.raises(ScaffoldError, match="already exists"):
        module_command("secrets", {"secrets"})
    made = scaffold_module(tmp_path / "m", "jobs_daily", within=Surroundings(tmp_path))
    assert '"jobs-daily"' in (made.directory / "module.py").read_text(encoding="utf-8")


def test_a_description_with_quotes_makes_a_module_that_loads(tmp_path: Path) -> None:
    title = 'Say "hi" to C:\\new """ and\nmore"'
    made = scaffold_module(tmp_path / "m", "greeter", title=title, within=Surroundings(tmp_path))
    tomllib.loads((made.directory / "kdx_module.toml").read_text(encoding="utf-8"))
    compile((made.directory / "module.py").read_text(encoding="utf-8"), "module.py", "exec")


# -- prompts -----------------------------------------------------------------------------------


@pytest.mark.posix
def test_ctrl_c_at_a_prompt_ends_the_command(monkeypatch: pytest.MonkeyPatch) -> None:
    """The chassis handler only records the signal; at a prompt nobody would read the record."""
    seen: list[int] = []
    before = signal.signal(signal.SIGINT, lambda number, _frame: seen.append(number))

    def ask(_prompt: str = "") -> str:
        os.kill(os.getpid(), signal.SIGINT)
        return "went on"

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr(prompts.getpass, "getpass", ask)
    try:
        for prompt in (prompts.ask_line, prompts.ask_hidden):
            with pytest.raises(KeyboardInterrupt):
                prompt("? ")
        assert not seen and signal.getsignal(signal.SIGINT) is not signal.default_int_handler
    finally:
        signal.signal(signal.SIGINT, before)


def test_the_wizard_takes_a_new_name_and_skips_what_is_optional() -> None:
    got: dict[str, Any] = {}

    def add(request: Any) -> int:
        got.update({key: request.option(key) for key in ("name", "days", "note")})
        return 0

    args = (
        CliArgument(("name",)),
        CliArgument(("--days",), dest="days", type="int"),
        CliArgument(("--note",), dest="note"),
    )
    command = CliCommand(name="add", help="new", handler=add, group="core", args=args)
    ux, printed = make_ux(["add", "zoe", "", "", "Quit"], interactive=True)
    assert RootWizard(ux, FakeContext(), [command]).run() == 0
    assert got == {"name": "zoe", "days": None, "note": None}, printed.getvalue()


# -- files that are not ours ----------------------------------------------------------------------


def test_an_installed_catalogue_is_never_written(tmp_path: Path, capsys: Out) -> None:
    installed = tmp_path / "lib" / "site-packages" / "kdx_core" / "locales"
    installed.mkdir(parents=True)
    assert may_write(installed, "kdx", ["kdx", "shop"]) is False
    assert "shop" in capsys.readouterr().out
    assert may_write(tmp_path / "locales", "shop", ["kdx", "shop"]) is True


def test_every_locale_writer_asks_first(
    project_root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from kdx_core.cli import language

    monkeypatch.setattr(language, "may_write", lambda *_a: False)
    monkeypatch.setattr(language, "save", lambda *_a: pytest.fail("wrote a catalogue"))
    (tmp_path / "in.json").write_text("{}", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.py").write_text("write_line('new')\n", encoding="utf-8")
    for argv in (
        ["extract", "--source", str(tmp_path / "src")],
        ["tidy"],
        ["add", "hu"],
        ["apply", "sk", str(tmp_path / "in.json")],
    ):
        assert main([*base_args(project_root), "locale", *argv]) == 2, argv


@pytest.mark.posix
def test_a_hard_linked_copy_keeps_its_content(tmp_path: Path) -> None:
    """uv links site-packages to its cache: writing in place changed every environment."""
    path, cached = tmp_path / "kdx.po", tmp_path / "cached.po"
    path.write_text("old", encoding="utf-8")
    os.link(path, cached)
    save(path, "new")
    assert (path.read_text(encoding="utf-8"), cached.read_text(encoding="utf-8")) == ("new", "old")


@pytest.mark.posix
def test_a_parent_that_cannot_be_listed_is_passed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed, below = tmp_path / "closed", tmp_path / "closed" / "mine"
    below.mkdir(parents=True)
    real = Path.iterdir

    def listing(self: Path) -> Any:
        if self == closed:
            raise PermissionError(13, "no", str(self))
        return real(self)

    monkeypatch.setattr(Path, "iterdir", listing)
    assert discover_root(start=below, environ={}) == below


def test_a_failed_service_install_leaves_no_unit(
    project_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kdx_core.cli import service

    unit = tmp_path / "unit" / "demo.service"
    plan: Any = SimpleNamespace(
        platform="linux",
        definition_path=unit,
        definition="[Unit]\n",
        encoding="utf-8",
        install=(["x"],),
    )
    monkeypatch.setattr(service, "_plan", lambda _request: plan)
    failed = subprocess.CompletedProcess(["x"], 1, "", "no bus")
    monkeypatch.setattr(service, "_runner", lambda _request: lambda _argv: failed)
    chassis = SimpleNamespace(paths=SimpleNamespace(root=project_root))
    request: Any = SimpleNamespace(flag=lambda _name: False, options={"chassis": chassis})
    assert service._install(request) == 1 and not unit.exists()
    unit.write_text("the one in use", encoding="utf-8")
    assert service._install(request) == 1 and unit.exists()


@pytest.mark.posix
def test_the_installer_speaks_when_asked_for_an_unknown_language(tmp_path: Path) -> None:
    script = ["sh", str(ROOT / "install.sh"), "--dry-run", "--yes"]
    env = {**os.environ, "HOME": str(tmp_path)}

    def run(*more: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*script, *more], capture_output=True, text=True, env=env, timeout=60, check=False
        )

    said = run("--lang", "de").stdout
    assert "Step 1" in said
    assert "Installed." not in said and "nothing was changed" in said
    missing = run("--lang")
    assert missing.returncode == 2 and "needs a value" in missing.stderr
    assert io.StringIO(missing.stderr).readline().startswith("--lang")


@pytest.mark.posix
def test_the_installer_piped_into_a_shell_installs_no_foreign_project(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "shop"\n', encoding="utf-8")
    done = subprocess.run(
        ["sh", "-s", "--", "--dry-run", "--yes"],
        input=(ROOT / "install.sh").read_text(encoding="utf-8"),
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path)},
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert str(tmp_path) not in "".join(
        line for line in done.stdout.splitlines() if "uv tool install" in line
    )
    assert f"uv tool install --force kdx-core=={__version__}" in done.stdout
    assert "git: not needed" in done.stdout  # an index install asks for no git


@pytest.mark.posix
def test_the_installer_looks_for_git_only_when_the_source_needs_it(tmp_path: Path) -> None:
    source = "kdx-core @ git+https://github.com/korodexios/kdx-core.git"
    done = subprocess.run(
        ["sh", str(ROOT / "install.sh"), "--dry-run", "--yes", "--lang", "en", "--source", source],
        capture_output=True,
        text=True,
        env={**os.environ, "HOME": str(tmp_path)},
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "git: not needed" not in done.stdout
    assert "git found" in done.stdout or "git not found" in done.stderr
