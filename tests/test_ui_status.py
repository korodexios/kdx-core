"""Row status, counts and technical fields in the manifest."""

from __future__ import annotations

from typing import Any

from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_status import TECHNICAL_PATTERNS

TABLE: dict[str, Any] = {
    "id": "loans",
    "type": "table",
    "source": "/api/v1/library/loans",
    "path": "loans",
    "columns": ["title", {"key": "state", "kind": "chip"}, "created"],
}


def _build(panel: dict[str, Any] | None = None, **area: Any) -> dict[str, Any]:
    ui = {"panels": [{**TABLE, **(panel or {})}], **area}
    return build_manifest([("library", ui)])


def _messages(manifest: dict[str, Any]) -> list[str]:
    return [issue["message"] for issue in manifest["issues"]]


def test_valid_declarations_round_trip() -> None:
    manifest = _build(
        {
            "status": {"column": "state", "map": {"pending": "waiting"}, "since": "created"},
            "counts": "/api/v1/library/loans/counts",
            "technical": ["checksum", "*_key"],
            "show": ["owner_id"],
            "detail": {
                "source": "/api/v1/library/loans/{title}",
                "path": "loan",
                "technical": ["etag"],
            },
        },
        counts="/api/v1/library/counts",
    )
    entry = manifest["modules"][0]
    panel = entry["panels"][0]
    assert manifest["issues"] == []
    assert panel["status"] == {
        "column": "state",
        "map": {"pending": "waiting"},
        "since": "created",
    }
    assert panel["counts"] == "/api/v1/library/loans/counts"
    assert panel["technical"] == ["checksum", "*_key"] and panel["show"] == ["owner_id"]
    assert panel["detail"]["technical"] == ["etag"]
    assert entry["counts"] == "/api/v1/library/counts"


def test_undeclared_keys_stay_absent() -> None:
    panel = _build()["modules"][0]["panels"][0]
    assert not {"status", "counts", "technical", "show"} & set(panel)


def test_bad_map_state_is_reported() -> None:
    manifest = _build({"status": {"column": "state", "map": {"pending": "waitting"}}})
    assert any("waitting" in m and "waiting" in m for m in _messages(manifest))


def test_status_columns_must_exist() -> None:
    manifest = _build({"status": {"column": "nope", "since": "later"}})
    messages = _messages(manifest)
    assert any("status.column 'nope'" in m for m in messages)
    assert any("status.since 'later'" in m for m in messages)
    assert "status" not in manifest["modules"][0]["panels"][0]


def test_status_needs_a_column_and_a_table() -> None:
    assert any("needs 'column'" in m for m in _messages(_build({"status": {}})))
    assert any("must be a table" in m for m in _messages(_build({"status": "state"})))
    text = {"id": "t", "type": "text", "text": "x", "status": {"column": "a"}}
    manifest = build_manifest([("library", {"panels": [text]})])
    assert any("not on 'text'" in m for m in _messages(manifest))


def test_status_unknown_key_is_reported() -> None:
    manifest = _build({"status": {"column": "state", "colum": "x"}})
    assert any("status key 'colum'" in m for m in _messages(manifest))


def test_counts_must_be_a_control_plane_route() -> None:
    for bad in ("http://elsewhere/x", "/other/x", "/api/v1/../x"):
        manifest = _build({"counts": bad}, counts=bad)
        assert [m for m in _messages(manifest) if "control-plane route" in m] != []
        panel = manifest["modules"][0]["panels"][0]
        assert "counts" not in panel and "counts" not in manifest["modules"][0]


def test_badge_is_gone_and_hints_counts() -> None:
    manifest = _build(badge="/api/v1/library/overdue")
    assert any("'badge'" in m and "'counts'" in m for m in _messages(manifest))
    assert "badge" not in manifest["modules"][0]


def test_name_in_both_lists_and_bad_entries_are_reported() -> None:
    manifest = _build({"technical": ["etag", "bad name"], "show": ["etag"]})
    messages = _messages(manifest)
    assert any("'etag' is in both" in m for m in messages)
    assert any("'bad name'" in m for m in messages)
    assert any("must be a list" in m for m in _messages(_build({"show": "etag"})))


def test_technical_on_other_panel_types_is_reported() -> None:
    log = {"id": "l", "type": "log", "source": "/api/v1/x", "technical": ["id"]}
    manifest = build_manifest([("library", {"panels": [log]})])
    assert any("not on 'log'" in m for m in _messages(manifest))


def test_a_range_key_in_status_map_is_reported() -> None:
    manifest = _build({"status": {"column": "state", "map": {"pending": "waiting", ">0": "error"}}})
    assert any("status.map takes exact values" in m for m in _messages(manifest))
    assert manifest["issues"] and len(manifest["issues"]) == 1


def test_default_patterns() -> None:
    assert "sha*" in TECHNICAL_PATTERNS and "*_id" in TECHNICAL_PATTERNS
