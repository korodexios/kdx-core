"""The built-in module 'updates': does a newer version of the application exist?"""

from __future__ import annotations

import http.server
import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.chassis import Chassis
from kdx_core.modules.updates import source as sources
from kdx_core.modules.updates.source import SourceError, address_of, read_newest

from .test_console_role import fetch, port_of
from .test_console_token import TOKEN, build

NOTES = "https://pears.example/1.4.0"


class Shelf(http.server.ThreadingHTTPServer):
    """Answers what the test puts on it and remembers who asked for what."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.answer: Any = {"version": "1.4.0", "notes": NOTES}
        self.status = 200
        self.asked: list[tuple[str, dict[str, str]]] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        shelf: Any = self.server
        shelf.asked.append((self.path, dict(self.headers)))
        body = (
            shelf.answer if isinstance(shelf.answer, bytes) else json.dumps(shelf.answer).encode()
        )
        self.send_response(shelf.status)
        if shelf.status == 302:
            self.send_header("Location", f"{shelf.url}/elsewhere")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: Any) -> None:
        return


@pytest.fixture
def shelf() -> Iterator[Shelf]:
    server = Shelf()
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield server
    server.shutdown()
    server.server_close()
    worker.join(5)


@pytest.fixture
def started() -> Iterator[Any]:
    made: list[Chassis] = []

    def start(root: Path, **settings: Any) -> Chassis:
        keys = {
            name if "." in name else f"modules.updates.{name}": value
            for name, value in settings.items()
        }
        made.append(build(root, **{"core.project.version": "1.3.2", **keys}))
        return made[-1]

    yield start
    for chassis in made:
        chassis.shutdown()


def module_of(chassis: Chassis) -> Any:
    return chassis.registry.get("updates").module  # type: ignore[union-attr]


def tasks(chassis: Chassis) -> list[str]:
    assert chassis.scheduler is not None
    return [task.name for task in chassis.scheduler.tasks()]


def entry_of(chassis: Chassis) -> dict[str, Any] | None:
    manifest = fetch(port_of(chassis), "GET", "/api/v1/ui/manifest", TOKEN)[1]
    assert manifest["issues"] == []
    return next((item for item in manifest["modules"] if item["module"] == "updates"), None)


# -- the source -----------------------------------------------------------------------


def test_an_address_names_the_version_and_the_page_with_the_news(shelf: Shelf) -> None:
    found = read_newest(shelf.url, token="not-for-you")
    assert (found.version, found.notes) == ("1.4.0", NOTES)
    ((_, headers),) = shelf.asked
    assert "Authorization" not in headers
    assert headers["User-Agent"] == "kdx-updates", "the request says nothing about this machine"


def test_a_repository_is_asked_for_its_latest_release(
    shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert address_of("pears/shop") == "https://api.github.com/repos/pears/shop/releases/latest"
    monkeypatch.setattr(sources, "GITHUB_API", shelf.url)
    shelf.answer = {"tag_name": "v2.0.1", "html_url": NOTES}
    assert read_newest("pears/shop", token="hush").version == "2.0.1"
    ((path, headers),) = shelf.asked
    assert path == "/repos/pears/shop/releases/latest"
    assert headers["Authorization"] == "Bearer hush"


@pytest.mark.parametrize(
    "wrong", ["", "pears", "ftp://pears.example/v", "file:///etc/passwd", "a b/c"]
)
def test_what_is_no_source(wrong: str) -> None:
    with pytest.raises(SourceError, match="owner/name"):
        address_of(wrong)


@pytest.mark.parametrize(
    ("status", "answer", "says"),
    [
        (404, {}, "HTTP 404"),
        (302, {"version": "9.9.9"}, "HTTP 302"),
        (200, b"<html>", "JSON object"),
        (200, ["1.4.0"], "JSON object"),
        (200, {"version": "tomorrow"}, "names no version"),
        (200, {}, "names no version"),
        pytest.param(200, b" " * (sources.MAX_BYTES + 5), "JSON object", id="too-long"),
    ],
)
def test_an_answer_that_is_none(shelf: Shelf, status: int, answer: Any, says: str) -> None:
    shelf.status, shelf.answer = status, answer
    with pytest.raises(SourceError, match=says):
        read_newest(shelf.url)
    assert len(shelf.asked) == 1, "a redirect is not followed"


def test_notes_are_shown_only_as_a_web_address(shelf: Shelf) -> None:
    shelf.answer = {"version": "1.4.0", "notes": "javascript:alert(1)"}
    assert read_newest(shelf.url).notes == ""


# -- the module -----------------------------------------------------------------------


def test_it_is_off_until_a_source_is_set(project_root: Path, started: Any) -> None:
    chassis = started(project_root)
    assert "updates" not in tasks(chassis)
    assert entry_of(chassis) is None
    assert module_of(chassis).diagnostics() == ()


def test_a_newer_version_is_said_everywhere_and_announced_once(
    project_root: Path, started: Any, shelf: Shelf
) -> None:
    chassis = started(project_root, source=shelf.url, command="updates show")
    assert "updates" in tasks(chassis)
    heard: list[Any] = []
    chassis.bus.subscribe("updates.available", lambda event: heard.append(event.payload))
    module = module_of(chassis)
    module.check_when_due()
    module.check_when_due()  # not due again
    assert len(shelf.asked) == 1
    module.check()
    assert [item["newest"] for item in heard] == ["1.4.0"]
    view = fetch(port_of(chassis), "GET", "/api/v1/updates", TOKEN)[1]
    assert (view["installed"], view["newest"], view["available"]) == ("1.3.2", "1.4.0", True)
    assert fetch(port_of(chassis), "GET", "/api/v1/updates/counts", TOKEN)[1] == {"waiting": 1}
    (check,) = module.diagnostics()
    assert check.severity == "info"
    assert "1.4.0" in check.message and check.hint == "kdx updates show"
    entry = entry_of(chassis)
    assert entry is not None
    buttons = entry["panels"][1]["buttons"]
    assert [(item["command"], item["danger"]) for item in buttons] == [
        ("updates check", False),
        ("updates show", True),
    ]


@pytest.mark.parametrize("newest", ["1.3.2", "1.3.1"])
def test_the_same_or_an_older_version_is_no_news(
    project_root: Path, started: Any, shelf: Shelf, newest: str
) -> None:
    shelf.answer = {"version": newest}
    chassis = started(project_root, source=shelf.url)
    assert module_of(chassis).check()["available"] is False
    assert module_of(chassis).diagnostics() == ()


def test_without_an_answer_the_last_one_stays_and_nothing_is_said(
    project_root: Path, started: Any, shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = module_of(started(project_root, source=shelf.url))
    module.check()
    shelf.status = 503
    late = time.time() + 2 * 86_400
    monkeypatch.setattr(time, "time", lambda: late)
    module.check_when_due()
    assert len(shelf.asked) == 2
    assert module.view()["newest"] == "1.4.0"


def test_another_source_forgets_the_answer_of_the_first(
    project_root: Path, started: Any, shelf: Shelf
) -> None:
    first = started(project_root, source=shelf.url)
    module_of(first).check()
    first.shutdown()
    assert module_of(started(project_root, source="pears/shop")).view()["newest"] == ""


@pytest.mark.parametrize("every", ["off", False])
def test_off_asks_only_on_request(
    project_root: Path, started: Any, shelf: Shelf, every: Any
) -> None:
    chassis = started(project_root, source=shelf.url, every=every)
    assert "updates" not in tasks(chassis)
    assert module_of(chassis).check()["available"] is True


@pytest.mark.parametrize("settings", [{"source": "pears"}, {"source": "a/b", "every": "often"}])
def test_settings_that_find_nothing_are_a_warning(
    project_root: Path, started: Any, settings: dict[str, str]
) -> None:
    chassis = started(project_root, **settings)
    assert "updates" not in tasks(chassis)
    (check,) = module_of(chassis).diagnostics()
    assert check.severity == "warning"


@pytest.mark.parametrize("version", ["", "tomorrow"])
def test_a_project_that_states_no_version_is_told_so(
    project_root: Path, started: Any, shelf: Shelf, version: str
) -> None:
    """The core's own number stands in elsewhere; compared with a release it would mislead."""
    chassis = started(project_root, source=shelf.url, **{"core.project.version": version})
    view = module_of(chassis).check()
    assert (view["installed"], view["available"]) == ("", False)
    (check,) = module_of(chassis).diagnostics()
    assert check.severity == "warning" and "core.project.version" in check.hint


def test_the_commands(project_root: Path, shelf: Shelf, capsys: pytest.CaptureFixture[str]) -> None:
    def kdx(*argv: str) -> tuple[int, str]:
        capsys.readouterr()
        code = main(["--home", str(project_root), "--no-log-file", "--no-color", *argv])
        printed = capsys.readouterr()
        return code, printed.out + printed.err

    code, out = kdx("updates", "check")
    assert code == 1 and "modules.updates.source" in out
    local = (
        f"core: {{project: {{version: 1.3.2}}}}\nmodules: {{updates: {{source: '{shelf.url}'}}}}\n"
    )
    (project_root / "kdx.local.yml").write_text(local, encoding="utf-8")
    assert "kdx updates check" in kdx("updates", "show")[1]
    assert not shelf.asked
    code, out = kdx("updates", "check", "--json")
    assert code == 0 and json.loads(out)["available"] is True
    code, out = kdx("updates", "show")
    assert code == 0 and "a newer version is available" in out and NOTES in out
    shelf.status = 500
    code, out = kdx("updates", "check")
    assert code == 1 and "HTTP 500" in out


def test_the_screen_says_in_a_sentence_whether_there_is_a_newer_version(
    project_root: Path, started: Any
) -> None:
    module = module_of(started(project_root, source="pears/shop"))
    assert module.screen()["sentence"] == "The source was not asked yet"
    kept = {
        "source": "pears/shop",
        "version": "9.0.0",
        "notes": "Pears\n\x1b\n" + "x" * 900,
        "checked_at": 5.0,
    }
    module._keep(kept)
    installed = module.view()["installed"]
    told = module.screen()
    assert told["sentence"] == f"Version 9.0.0 is available, this is {installed}"
    assert (told["state"], told["at"]) == ("waiting", 5.0)
    assert [row["text"] for row in told["events"]] == ["Pears", "x" * 160]
    module._keep({**kept, "version": installed})
    assert module.screen()["sentence"] == f"Version {installed} is the newest"
    assert module.screen()["state"] == "ok"


def test_home_folds_the_card_until_a_newer_version_waits(project_root: Path, started: Any) -> None:
    card = module_of(started(project_root, source="pears/shop")).ui_spec()["cards"][0]
    assert card["path"] == "waiting"  # 0 is folded away on Home
    assert card["states"] == {">0": "waiting"}
