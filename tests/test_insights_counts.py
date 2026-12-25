"""Counting for the person's own overview: sums only, declared names only, never free text."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kdx_core.modules.insights.counts import MAX_ROWS, Counts, EventError, declare

DAY = 86_400.0
MONDAY = 1_766_361_600.0  # 2025-12-22 00:00 UTC
EXPORT = declare(
    "shelf", "export", {"text": "A list was exported", "words": {"format": ["pdf", "csv"]}}
)


def counts(path: Path, now: float = MONDAY) -> Counts:
    made = Counts(path, version="1.2.0", clock=lambda: now)
    made.allow([EXPORT])
    return made


def test_a_declared_event_is_summed_by_week_version_and_word(tmp_path: Path) -> None:
    made = counts(tmp_path / "c.json")
    for seconds in (0.2, 0.3, 9.0):
        made.add("shelf", "export", seconds=seconds, words={"format": "pdf"})
    made.add("shelf", "export", ended="failed", words={"format": "csv"})
    pdf, csv = sorted(made.rows(), key=lambda row: -row["count"])
    assert (pdf["week"], pdf["version"], pdf["count"]) == ("2025-W52", "1.2.0", 3)
    assert pdf["words"] == {"format": "pdf"} and pdf["ended"] == {"done": 3}
    assert pdf["median"] <= 0.5 and pdf["slowest"] >= 9.0
    assert csv["ended"] == {"failed": 1} and csv["median"] is None


@pytest.mark.parametrize(
    ("event", "words", "ended"),
    [
        ("import", {}, "done"),  # nobody declared it
        ("export", {"format": "/home/jana/list.pdf"}, "done"),  # not one of the listed words
        ("export", {"name": "jana"}, "done"),
        ("export", {}, "Permission denied: /home/jana"),
    ],
)
def test_what_is_not_declared_is_refused_and_not_kept(
    tmp_path: Path, event: str, words: dict[str, str], ended: str
) -> None:
    made = counts(tmp_path / "c.json")
    with pytest.raises(EventError):
        made.add("shelf", event, words=words, ended=ended)
    made.save()
    assert made.rows() == [] and "jana" not in (tmp_path / "c.json").read_text()


@pytest.mark.parametrize(
    "said",
    [
        {},  # no sentence for people
        {"text": "x", "words": {"format": "pdf"}},  # one word is not a list
        {"text": "x", "words": {"format": []}},
        {"text": "x", "words": {"format": ["a b/c"]}},
        {"text": "x", "words": {f"w{n}": ["a"] for n in range(9)}},
    ],
)
def test_a_wrong_declaration_is_refused(said: dict[str, object]) -> None:
    with pytest.raises(EventError):
        declare("shelf", "export", said)


def test_the_sums_survive_a_restart_and_old_weeks_go(tmp_path: Path) -> None:
    path = tmp_path / "c.json"
    first = counts(path)
    first.add("shelf", "export")
    first.save()
    again = counts(path)
    again.add("shelf", "export")
    assert [row["count"] for row in again.rows()] == [2]
    again.save()
    later = counts(path, MONDAY + 60 * 7 * DAY)
    assert later.rows() == []


def test_a_damaged_file_starts_anew_and_a_clear_removes_it(tmp_path: Path) -> None:
    path = tmp_path / "c.json"
    path.write_text("{")
    made = counts(path)
    made.add("shelf", "export")
    made.save()
    assert json.loads(path.read_text())["rows"]
    made.clear()
    assert made.rows() == [] and not path.exists()


def test_the_number_of_rows_has_a_limit(tmp_path: Path) -> None:
    made = Counts(tmp_path / "c.json", version="1", clock=lambda: MONDAY)
    made.allow([declare("shelf", f"e{n}", {"text": "x"}) for n in range(MAX_ROWS + 5)])
    for n in range(MAX_ROWS + 5):
        made.add("shelf", f"e{n}")
    assert len(made.rows()) == MAX_ROWS and made.dropped == 5
