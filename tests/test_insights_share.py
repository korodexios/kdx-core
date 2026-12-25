"""What the sums say in sentences, and exactly what leaves the machine once a person allows it."""

from __future__ import annotations

import http.server
import inspect
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.modules.insights import sharing
from kdx_core.modules.insights.sentences import sentences
from kdx_core.modules.insights.sharing import Share, body_of

from .test_console_role import fetch, port_of
from .test_console_token import TOKEN
from .test_insights_module import root, started  # noqa: F401  (fixtures)

WEEK = "2026-W50"


def row(event: str, *, module: str = "commands", **more: Any) -> dict[str, Any]:
    ended = more.pop("ended", {"done": 10})
    return {
        "week": WEEK,
        "version": "1.0.0",
        "module": module,
        "event": event,
        "words": {},
        "count": sum(ended.values()),
        "ended": ended,
        "median": None,
        "slowest": None,
        "text": "",
        **more,
    }


def say(message: str, **fields: Any) -> str:
    return message.format(**fields)


def told(*rows: dict[str, Any]) -> list[str]:
    return [item["text"] for item in sentences(list(rows), WEEK, say)]


def test_the_sentences_name_what_stands_out() -> None:
    assert told(row("a.b")) == ["Nothing stands out."]
    assert "a b takes up to 30 s" in told(row("a.b", median=10.0, slowest=30.0), row("c"))[0]
    assert "4 of 10" in told(row("a.b", ended={"done": 6, "failed": 4}))[0]
    left = told(
        row("a.b", module="forms", ended={"done": 5}),
        row("a.b", module="forms", ended={"left": 4}, words={"field": "folder"}),
    )
    assert "4 of 9" in left[0] and "folder" in left[0]
    lost = [row("home", module="searches", words={"found": word}) for word in ("yes", "no")]
    assert "10 of 20" in told(*lost)[0]


def test_a_newer_version_that_is_slower_is_named() -> None:
    old = row("a.b", median=1.0, slowest=1.0)
    new = row("a.b", median=5.0, slowest=5.0, version="1.1.0")
    assert "Since version 1.1.0 a b takes 5 s instead of 1 s." in told(old, new)


def test_few_things_make_no_sentence() -> None:
    assert told(row("a.b", ended={"failed": 2})) == ["Nothing stands out."]


ALL = frozenset({"use", "speed", "reliability"})


def test_the_body_holds_sums_only_and_small_numbers_as_a_few() -> None:
    rows = [row("a.b", ended={"done": 7, "failed": 2}, median=1.0, slowest=5.0, text="Secret")]
    body = body_of(rows, groups=ALL, app="pears", core="0.24.0", facts={"https": True})
    assert body == {
        "schema": 1,
        "app": "pears",
        "core": "0.24.0",
        "rows": [
            {
                "week": WEEK,
                "version": "1.0.0",
                "module": "commands",
                "event": "a.b",
                "words": {},
                "count": 9,
                "median": 1.0,
                "slowest": 5.0,
                "ended": {"done": 7, "failed": "a few"},
            }
        ],
    }


def test_each_group_is_left_out_alone() -> None:
    rows = [row("a.b", median=1.0, slowest=5.0)]

    def keys(*groups: str) -> set[str]:
        body = body_of(rows, groups=frozenset(groups), app="", core="", facts={"https": True})
        return set(body) | set(body["rows"][0] if body["rows"] else ())

    assert "count" not in keys("speed") and "median" in keys("speed")
    assert "median" not in keys("use") and "ended" in keys("reliability")
    assert keys() == {"schema", "app", "core", "rows"}
    assert "security" in keys("security") and "security" not in keys("use")


def test_the_sender_knows_nothing_of_the_debug_record() -> None:
    source = inspect.getsource(sharing)
    assert "steps" not in source.lower() and "from .debug" not in source


class Post(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.got: list[tuple[str, dict[str, str], bytes]] = []
        self.status = 200

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/in"


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        post: Any = self.server
        body = self.rfile.read(int(self.headers["Content-Length"]))
        post.got.append((self.path, dict(self.headers), body))
        self.send_response(post.status)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *_args: Any) -> None:
        return


@pytest.fixture
def post() -> Iterator[Post]:
    server = Post()
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield server
    server.shutdown()
    server.server_close()
    worker.join(5)


def test_a_week_is_sent_once_when_it_is_over_and_logged_word_for_word(
    post: Post, tmp_path: Path
) -> None:
    share = Share(tmp_path / "sent.json")
    rows = [row("a.b"), row("c", week="2026-W51")]

    def send() -> int:
        return share.send_due(
            {"own": post.url}, rows, this_week="2026-W51", build=lambda some: {"rows": some}
        )

    assert (send(), send()) == (1, 0)
    ((path, headers, raw),) = post.got
    assert json.loads(raw) == {"rows": [rows[0]]} and path == "/in"
    assert headers["User-Agent"] == "kdx-insights" and "Cookie" not in headers
    (logged,) = share.log()
    assert logged["body"] == json.loads(raw) and logged["to"] == post.url


def test_a_refused_week_is_tried_again_and_is_not_called_sent(post: Post, tmp_path: Path) -> None:
    share = Share(tmp_path / "sent.json")
    post.status = 500

    def send() -> int:
        return share.send_due(
            {"own": post.url}, [row("a.b")], this_week="2026-W51", build=lambda some: {"r": some}
        )

    assert send() == 0 and share.log() == []
    post.status = 200
    assert send() == 1


def test_nothing_leaves_until_a_place_is_switched_on(
    started: Any,  # noqa: F811
    post: Post,
) -> None:
    chassis = started("full")
    port = port_of(chassis)
    chassis.context.scope("shelf").count("export", format="pdf")
    assert fetch(port, "GET", "/api/v1/insights", TOKEN)[1]["places"] == []
    module: Any = chassis.registry.get("insights").module
    module.tick()
    assert post.got == []
    preview = fetch(port, "GET", "/api/v1/insights", TOKEN)[1]["preview"]
    assert preview["rows"][0]["count"] == "a few" and "text" not in preview["rows"][0]


def test_a_message_shows_first_what_it_would_be(started: Any, post: Post) -> None:  # noqa: F811
    chassis = started("full")
    port = port_of(chassis)

    def write(**said: Any) -> tuple[int, Any]:
        return fetch(port, "POST", "/api/v1/insights/message", TOKEN, said)[:2]

    status, made = write(text="Bigger letters\nplease & thanks", technical=True)
    assert status == 200 and made["url"].startswith(
        "https://github.com/korodexios/kdx-core/issues/new?title=Bigger+letters&body="
    )
    assert "%26+thanks" in made["url"] and "python: " in made["body"]
    assert write(text=" ")[0] == 400 and write(text="x" * 4001)[0] == 400
    assert write(text="x", to="app")[0] == 400  # this application names nobody


def test_a_message_to_the_author_is_sent_only_when_asked(root: Path, post: Post) -> None:  # noqa: F811
    from .test_console_token import build

    extra = {"modules.insights.author_address": post.url, "modules.insights.app": "pears"}
    chassis = build(root, **extra)
    try:
        port = port_of(chassis)
        said = {"text": "Hello", "to": "app"}
        made = fetch(port, "POST", "/api/v1/insights/message", TOKEN, said)[1]
        assert post.got == [] and "sent" not in made
        done = fetch(port, "POST", "/api/v1/insights/message", TOKEN, {**said, "send": True})[1]
        assert done["sent"] is True
        assert json.loads(post.got[0][2]) == made["body"] == done["body"]
        assert made["body"]["app"] == "pears"
        (logged,) = fetch(port, "GET", "/api/v1/insights", TOKEN)[1]["sent"]
        assert logged["body"] == made["body"]
    finally:
        chassis.shutdown()


def test_a_place_without_an_address_cannot_be_switched_on(
    root: Path,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    from kdx_core.cli.entry import main

    def run(*words: str) -> int:
        return main(["--home", str(root), "--no-log-file", "--no-color", *words])

    assert run("insights", "share", "own", "on") != 0
    assert run("config", "set", "modules.insights.own_address", "https://in.example.org/x") == 0
    assert run("insights", "share", "own", "on") == 0
    capsys.readouterr()
    assert run("insights", "show", "--json") == 0
    assert json.loads(capsys.readouterr().out)["places"] == [
        {"id": "own", "address": "https://in.example.org/x", "on": True}
    ]
