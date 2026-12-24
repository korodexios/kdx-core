"""One status vocabulary: the six state words and the maps that use them."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from kdx_core.kernel.ui_states import SEVERITY, STATES, ranges_of, states_map
from kdx_core.kernel.ui_theme import ThemeError, parse_theme
from kdx_core.kernel.ui_tree import TreeError, node, nodes_payload

from .test_ui_extras import messages, one
from .test_ui_manifest import panel_of

CORE = Path(__file__).resolve().parents[1] / "src" / "kdx_core"


class _Build:
    def __init__(self) -> None:
        self.issues: list[str] = []

    def issue(self, message: str, ident: str = "") -> None:
        self.issues.append(message)


def test_the_six_words_are_in_severity_order() -> None:
    assert STATES == ("error", "waiting", "warning", "running", "ok", "done")
    assert SEVERITY == {"error": 0, "waiting": 1, "warning": 2, "running": 3, "ok": 4, "done": 5}


def test_a_map_keeps_known_states_and_reports_an_unknown_one_with_the_closest() -> None:
    build = _Build()
    found = states_map({"pending": "waiting", "failed": "error", "x": "warnin"}, build, "jobs")
    assert found == {"pending": "waiting", "failed": "error"}
    assert len(build.issues) == 1
    assert "state 'warnin' for 'x'" in build.issues[0]
    assert "did you mean 'warning'?" in build.issues[0]


def test_an_unknown_state_without_a_close_word_lists_the_six() -> None:
    build = _Build()
    assert states_map({"x": "loud"}, build, "jobs") == {}
    assert ", ".join(STATES) in build.issues[0]


def test_something_else_than_a_table_is_no_map() -> None:
    assert states_map(None, _Build(), "x") == {}
    assert states_map(["ok"], _Build(), "x") == {}


def test_the_old_key_tones_is_reported_as_unknown_with_the_hint_states() -> None:
    _panel, problems = panel_of(
        {
            "id": "jobs",
            "type": "table",
            "source": "/api/v1/queue",
            "path": "tasks",
            "columns": [{"key": "state", "kind": "chip", "tones": {"done": "ok"}}],
        }
    )
    assert any("'tones'" in text and "did you mean 'states'?" in text for text in problems)
    card = one(
        cards=[
            {
                "id": "overdue",
                "label": "x",
                "source": "/api/v1/library/stats",
                "path": "overdue",
                "tones": {"0": "ok"},
            }
        ]
    )
    assert any("'tones'" in m and "did you mean 'states'?" in m for m in messages(card))


def test_a_tree_node_takes_a_state_not_a_tone() -> None:
    assert node("a", "x", state="warning")["state"] == "warning"
    with pytest.raises(TreeError, match="state 'purple'"):
        node("a", "x", state="purple")


def test_a_tree_node_with_the_old_tone_key_is_reported_with_the_hint_state() -> None:
    with pytest.raises(TreeError, match="key 'tone' is not read; did you mean 'state'"):
        nodes_payload([{"id": "a", "label": "x", "tone": "warn"}])


@pytest.mark.parametrize(("old", "new"), [("warn", "warning"), ("bad", "error")])
def test_an_old_theme_token_is_refused_with_the_new_name(old: str, new: str) -> None:
    with pytest.raises(ThemeError, match=f"did you mean '{new}'"):
        parse_theme(f":root {{ --kdx-{old}: #ffffff; }}", ".css", "t.css")


def test_every_queue_state_has_its_state_in_the_job_list() -> None:
    """The queue's own statuses and the job_queue manifest agree: orange waits, red fails."""
    kernel = CORE / "kernel"
    queue = "".join(
        (kernel / name).read_text(encoding="utf-8") for name in ("queue.py", "queue_schema.py")
    )
    produced = set(re.findall(r"state='(\w+)'", queue))
    assert produced == {"queued", "running", "done", "failed", "cancelled"}
    manifest = tomllib.loads((CORE / "modules/job_queue/kdx_module.toml").read_text("utf-8"))
    columns = next(p for p in manifest["ui"]["panels"] if p["id"] == "tasks")["columns"]
    chip = next(c for c in columns if isinstance(c, dict) and c["key"] == "phase")
    assert chip["states"] == {
        "queued": "waiting",
        "running": "running",
        "stopping": "warning",
        "done": "done",
        "failed": "error",
        "cancelled": "done",
    }


def test_the_status_classes_use_the_six_words_only() -> None:
    static = CORE / "modules/web_console/static"
    css = (static / "shell.css").read_text(encoding="utf-8")
    js = (static / "shell.js").read_text(encoding="utf-8")
    rows = (static / "shell-rows.js").read_text(encoding="utf-8")
    common = (CORE / "resources/app/common/src/styles.css").read_text(encoding="utf-8")
    for rule in (".pill.error", ".pill.warning", ".pill.ok", ".notice.warning"):
        assert rule in css, rule
    assert ".pill.error" in common
    for old in (".pill.bad", ".notice.warn ", "pill bad", '" warn"'):
        assert old not in css + js + common, old
    words = re.search(r"const STATE_WORDS = \{(.*?)\n  \};", rows, re.S)
    assert words is not None
    table = words.group(1)
    assert re.search(r"waiting: \[[^\]]*\"queued\"[^\]]*\"pending\"", table)
    assert re.search(r"error: \[[^\]]*\"failed\"[^\]]*\"dead\"", table)
    assert re.search(r"done: \[[^\]]*\"done\"[^\]]*\"finished\"[^\]]*\"cancelled\"", table)


def test_the_chip_the_row_colour_and_the_sort_read_one_state_lookup() -> None:
    """status.map reaches the chip too, in any case; a value nothing names gets no colour."""
    static = CORE / "modules/web_console/static"
    shell = (static / "shell.js").read_text(encoding="utf-8")
    rows = (static / "shell-rows.js").read_text(encoding="utf-8")
    assert "STATE_WORDS" not in shell and "function stateOf" not in shell, "one lookup only"
    assert "K.rows.stateOf(value, column.states, column.ranges)" in shell
    assert "K.rows.withStatus(declared, panel.status)" in shell
    assert re.search(r"const rowState = \(status, row\) => stateOf\(", rows)
    lookup = re.search(r"function stateOf\(value, map, ranges\) \{(.*?)\n  \}", rows, re.S)
    assert lookup is not None
    body = lookup.group(1)
    assert "toLowerCase()" in body and '"done"' not in body
    assert "withStatus" in rows and "status.map" in rows


def test_states_split_exact_and_ranges() -> None:
    build = _Build()
    raw = {"0": "done", ">0": "waiting", ">=10": "error", "12 GB": "ok", "<-1.5": "warning"}
    assert states_map(raw, build, "jobs") == {"0": "done", "12 GB": "ok"}
    assert ranges_of(raw, build, "jobs") == [
        [">", 0, "waiting"],
        [">=", 10, "error"],
        ["<", -1.5, "warning"],
    ]
    assert build.issues == []
    assert ranges_of(None, build, "x") == [] and ranges_of(["a"], build, "x") == []


def test_a_key_that_is_not_a_number_after_the_operator_is_an_exact_value() -> None:
    raw = {">abc": "error", "> 1": "error", "=>1": "error", ">1e3": "error", ">": "error"}
    assert ranges_of(raw, _Build(), "x") == []
    assert set(states_map(raw, _Build(), "x")) == set(raw)


def test_bad_range_state_is_reported() -> None:
    build = _Build()
    assert ranges_of({">5": "warnin", ">9": "error"}, build, "jobs") == [[">", 9, "error"]]
    assert len(build.issues) == 1
    assert "state 'warnin' for '>5'" in build.issues[0]
    assert "did you mean 'warning'?" in build.issues[0]
    again = _Build()  # a range key is reported once, by ranges_of, not by states_map as well
    states_map({">5": "warnin"}, again, "jobs")
    assert again.issues == []


def test_card_and_chip_carry_ranges() -> None:
    table = {"id": "jobs", "type": "table", "source": "/api/v1/queue", "path": "tasks"}
    panel, problems = panel_of(
        {
            **table,
            "columns": [{"key": "n", "kind": "chip", "states": {"0": "done", ">0": "waiting"}}],
        }
    )
    assert problems == []
    assert panel["columns"][0]["states"] == {"0": "done"}
    assert panel["columns"][0]["ranges"] == [[">", 0, "waiting"]]
    only, _ = panel_of(
        {**table, "columns": [{"key": "n", "kind": "chip", "states": {">0": "waiting"}}]}
    )
    assert "states" not in only["columns"][0]
    assert only["columns"][0]["ranges"] == [[">", 0, "waiting"]]
    card = {"id": "open", "source": "/api/v1/library/stats", "path": "open"}
    manifest = one(cards=[{**card, "states": {"0": "done", ">0": "waiting", ">=5": "error"}}])
    (found,) = manifest["modules"][0]["cards"]
    assert found["states"] == {"0": "done"}
    assert found["ranges"] == [[">", 0, "waiting"], [">=", 5, "error"]]
    plain = one(cards=[{**card, "states": {"0": "done"}}])["modules"][0]["cards"][0]
    assert "ranges" not in plain


def test_the_shell_tries_the_exact_key_then_ranges_and_never_throws_on_other_values() -> None:
    static = CORE / "modules/web_console/static"
    rows = (static / "shell-rows.js").read_text(encoding="utf-8")
    overview = (static / "shell-overview.js").read_text(encoding="utf-8")
    lookup = re.search(r"function stateOf\(value, map, ranges\) \{(.*?)\n  \}", rows, re.S)
    assert lookup is not None
    body = lookup.group(1)
    assert body.index("own") < body.index("ranges") < body.index("STATE_WORDS")
    assert "Number.isFinite" in rows and "trim()" in rows
    assert "K.rows.stateOf(value, card.states, card.ranges)" in overview
    assert "(card.states || {})[String(value)]" not in overview
