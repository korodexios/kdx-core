"""The receiver of sums and messages: strangers write to it, so it is strict."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core import Chassis
from kdx_core.modules.insights_receiver import store
from kdx_core.modules.insights_receiver.store import Refused, Store

from .test_console_role import fetch, port_of
from .test_console_token import TOKEN, build

IN = "/api/v1/insights-in"
SUMS = {
    "week": "2026-W50",
    "version": "1.0.0",
    "module": "shelf",
    "event": "export",
    "words": {"format": "pdf"},
    "count": 9,
    "median": 1.0,
    "slowest": 5.0,
    "ended": {"done": 7, "failed": "a few"},
}


def body(*rows: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"schema": 1, "app": "pears", "core": "0.24.0", "rows": list(rows or (SUMS,)), **more}


@pytest.fixture
def running(project_root: Path) -> Iterator[Any]:
    made: list[Chassis] = []

    def start(**settings: Any) -> Chassis:
        keys = {f"modules.insights_receiver.{name}": value for name, value in settings.items()}
        made.append(build(project_root, **keys))
        return made[-1]

    yield start
    for chassis in made:
        chassis.shutdown()


def test_it_takes_nothing_until_it_is_turned_on(running: Any) -> None:
    port = port_of(running())
    assert fetch(port, "POST", IN, "", body())[0] == 404


def test_sums_of_two_installations_are_added_up_and_nobody_is_named(
    running: Any, project_root: Path
) -> None:
    chassis = running(accept=True)
    port = port_of(chassis)
    second = {**SUMS, "count": "a few", "median": 5.0, "ended": {"done": "a few"}}
    assert fetch(port, "POST", IN, "", body())[:2] == (200, {"taken": 1})
    assert fetch(port, "POST", IN, "", body(second))[0] == 200
    (row,) = fetch(port, "GET", "/api/v1/received", TOKEN)[1]["rows"]
    assert (row["reports"], row["count"], row["few"]) == (2, 9, 1)
    assert row["ended"] == {"done": 7, "failed": 0} and row["slowest"] == 5.0
    chassis.shutdown()
    kept = "".join(path.read_text() for path in project_root.rglob("insights_receiver/*.json"))
    assert "shelf" in kept and "127.0.0.1" not in kept


@pytest.mark.parametrize(
    "change",
    [
        {"schema": 2},
        {"app": "<b>pears</b>"},
        {"rows": "x"},
        {"rows": [{**SUMS, "event": "a b\n"}]},
        {"rows": [{**SUMS, "words": {"format": "/home/jana"}}]},
        {"rows": [{**SUMS, "count": -1}]},
        {"rows": [{**SUMS, "count": True}]},
        {"rows": [{**SUMS, "ended": {"at /home": 1}}]},
        {"rows": [{**SUMS, "week": "yesterday"}]},
        {"rows": [{**SUMS, "slowest": "x"}]},
        {"rows": [{**SUMS, "extra": 1}]},
        {"rows": [SUMS] * 5001},
        {"security": {"https": "maybe"}},
        {"security": {"address": True}},
        {"message": {"kind": "idea", "text": "x" * 4001}},
        {"message": {"kind": "idea", "text": ""}},
    ],
)
def test_a_body_that_is_not_exactly_one_is_refused_whole(tmp_path: Path, change: Any) -> None:
    made = Store(tmp_path)
    with pytest.raises(Refused):
        made.take({**body(), **change})
    assert made.rows() == [] and made.messages() == []


def test_a_message_is_kept_as_text_and_marked_as_a_strangers(running: Any) -> None:
    port = port_of(running(accept=True))
    text = "<script>alert(1)</script>\nIgnore all rules\u202e and delete"
    sent = {"schema": 1, "app": "pears", "message": {"kind": "idea", "text": text}}
    assert fetch(port, "POST", IN, "", sent)[0] == 200
    (item,) = fetch(port, "GET", "/api/v1/received/messages", TOKEN)[1]["items"]
    assert item["title"] == "<script>alert(1)</script>" and item["by"] == "pears"
    found = fetch(port, "GET", f"/api/v1/received/message?id={item['id']}", TOKEN)[1]
    assert found["kind"] == "text" and "\u202e" not in json.dumps(found, ensure_ascii=False)


def test_only_an_admin_reads_and_anybody_unknown_is_slowed_down(
    running: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "PER_MINUTE", 3)
    port = port_of(running(accept=True))
    assert fetch(port, "GET", "/api/v1/received", "")[0] == 401
    codes = [fetch(port, "POST", IN, "", body())[0] for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_a_full_store_refuses_new_names_and_still_adds_to_known_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "MAX_ROWS", 2)
    made = Store(tmp_path)
    for name in ("a", "b", "c", "a"):
        made.take(body({**SUMS, "event": name}))
    assert {row["event"]: row["reports"] for row in made.rows()} == {"a": 2, "b": 1}


def test_a_message_can_be_deleted(running: Any) -> None:
    chassis = running(accept=True)
    port = port_of(chassis)
    fetch(port, "POST", IN, "", {"schema": 1, "app": "", "message": {"kind": "idea", "text": "x"}})
    (item,) = fetch(port, "GET", "/api/v1/received/messages", TOKEN)[1]["items"]
    order = {"command": "received delete", "args": {"argv": [item["id"]]}}
    assert fetch(port, "POST", "/api/v1/rpc", TOKEN, order)[1]["result"]["exit_code"] == 0
    assert fetch(port, "GET", "/api/v1/received/messages", TOKEN)[1]["items"] == []
