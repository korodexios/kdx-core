"""What a page reports after a click, and the debug record that never leaves the machine."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from kdx_core.modules.insights import debug as debugging
from kdx_core.modules.insights.debug import Steps

from .test_console_role import fetch, people, port_of
from .test_console_token import TOKEN
from .test_insights_module import root, rows, started  # noqa: F401  (fixtures)

PAGE = "/api/v1/insights/page"


def report(chassis: Any, *events: dict[str, Any], token: str = TOKEN) -> tuple[int, Any]:
    return fetch(port_of(chassis), "POST", PAGE, token, {"events": list(events)})[:2]


def test_a_page_counts_clicks_forms_screens_and_searches(started: Any) -> None:  # noqa: F811
    chassis = started("full")
    status, body = report(
        chassis,
        {"kind": "clicks", "name": "updates check", "seconds": 0.3, "ended": "failed"},
        {"kind": "clicks", "name": "updates check", "seconds": 0.2, "again": True},
        {"kind": "forms", "name": "users add", "ended": "left", "field": "role"},
        {"kind": "screens", "name": "home", "seconds": 0.1},
        {"kind": "searches", "name": "home", "found": False},
    )
    assert (status, body) == (
        200,
        {"counted": 4, "on": True},
    )  # 'users' is the core's, not a module's
    told = {(row["module"], row["event"]): row["words"] for row in rows(chassis)}
    assert told[("searches", "home")] == {"found": "no"}
    assert ("screens", "home") in told and ("clicks", "updates.check") in told


@pytest.mark.parametrize(
    "event",
    [
        {"kind": "clicks", "name": "jana secret"},
        {"kind": "screens", "name": "home/jana"},
        {"kind": "forms", "name": "updates check", "field": "jana@example.org", "ended": "left"},
        {"kind": "people", "name": "home"},
        {"kind": "screens", "name": "home", "ended": "at /home/jana"},
        {"kind": "screens", "name": "home", "seconds": "jana"},
        {"kind": "events", "module": "commands", "name": "jana"},
        {"kind": "events", "module": "shelf", "name": "export", "words": {"format": "jana"}},
        {"kind": "events", "module": "shelf", "name": "jana"},
        {"kind": "events", "module": ["shelf"], "name": "export"},
        "jana",
    ],
)
def test_words_a_page_makes_up_are_dropped(started: Any, event: Any) -> None:  # noqa: F811
    chassis = started("full")
    assert report(chassis, event) == (200, {"counted": 0, "on": True})
    assert rows(chassis) == []


def test_a_page_counts_an_event_its_module_declares(started: Any) -> None:  # noqa: F811
    chassis = started("full")
    event = {"kind": "events", "module": "shelf", "name": "export", "words": {"format": "pdf"}}
    assert report(chassis, event) == (200, {"counted": 1, "on": True})
    assert rows(chassis)[0]["text"] == "A list was exported"


def test_a_page_reports_nothing_while_it_is_off_and_never_without_a_sign_in(
    started: Any,  # noqa: F811
) -> None:
    chassis = started()
    assert report(chassis, {"kind": "screens", "name": "home"}) == (
        200,
        {"counted": 0, "on": False},
    )
    assert report(chassis, {"kind": "screens", "name": "home"}, token="")[0] == 401
    assert report(chassis, *[{}] * 101)[0] == 400


def test_the_manifest_tells_the_page_whether_to_count(started: Any) -> None:  # noqa: F811
    def counting(chassis: Any) -> bool:
        return fetch(port_of(chassis), "GET", "/api/v1/ui/manifest", TOKEN)[1]["counting"]

    off = started()
    assert counting(off) is False
    off.shutdown()
    assert counting(started("basic")) is True


def test_a_terminal_command_over_the_daemon_is_counted_too(started: Any) -> None:  # noqa: F811
    chassis = started("full")
    fetch(port_of(chassis), "POST", "/api/v1/rpc", TOKEN, {"command": "updates show"})
    (row,) = rows(chassis)
    assert (row["module"], row["event"], row["ended"]) == ("commands", "updates.show", {"done": 1})


# -- debug -----------------------------------------------------------------------------


def test_debug_keeps_steps_with_the_trace_and_masks_secrets(started: Any) -> None:  # noqa: F811
    chassis = started("debug")
    command = {"command": "updates show", "args": {"argv": ["--json"]}}
    fetch(port_of(chassis), "POST", "/api/v1/rpc", TOKEN, command)
    try:
        raise ValueError("no such shelf")
    except ValueError:
        logging.getLogger("kdx.shelf").exception("failed: /x?password=hunter2")
    status, body, _ = fetch(port_of(chassis), "GET", "/api/v1/insights/steps", TOKEN)
    text = json.dumps(body)
    assert status == 200 and "updates show --json" in text
    assert "ValueError: no such shelf" in text and "hunter2" not in text


def test_only_an_admin_reads_the_steps(started: Any) -> None:  # noqa: F811
    chassis = started("debug")
    tokens = people(chassis)
    for role in ("viewer", "contributor", "operator"):
        assert fetch(port_of(chassis), "GET", "/api/v1/insights/steps", tokens[role])[0] == 403


def test_debug_ends_by_itself(
    started: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chassis = started("debug")
    module: Any = chassis.registry.get("insights").module
    assert module.level() == "debug"
    later = debugging.time.time() + 3601
    monkeypatch.setattr(debugging.time, "time", lambda: later)
    assert module.level() == "full"
    module.tick()
    assert chassis.context.note_step is None


def test_the_record_has_a_size_limit_and_a_longest_time(tmp_path: Path) -> None:
    steps = Steps(tmp_path / "s.jsonl", limit=20_000)
    steps.begin(10**9)
    assert steps.left() <= debugging.LONGEST
    for number in range(2000):
        steps.note("log", text=f"line {number}")
    assert (tmp_path / "s.jsonl").stat().st_size <= 20_000
    assert steps.read()[-1]["text"] == "line 1999"
    steps.clear()
    assert steps.read() == [] and steps.left() == 0
