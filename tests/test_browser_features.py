"""Browser features (camera, microphone ...): off unless an active module's [ui] asks for one."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from kdx_core.kernel.browser_features import (
    FEATURES,
    browser_summary,
    declared,
    policy,
    requested,
)
from kdx_core.kernel.http_files import SECURITY_HEADERS, page_headers
from kdx_core.kernel.ui_manifest import build_manifest

PANELS = [{"id": "talk", "type": "embed", "src": "/stt/"}]


def registry(**manifests: Any) -> Any:
    records = [
        SimpleNamespace(spec=SimpleNamespace(name=name, metadata={"ui": ui}))
        for name, ui in manifests.items()
    ]
    return SimpleNamespace(active=lambda: records)


def test_every_feature_is_off_by_default() -> None:
    assert policy() == ", ".join(f"{name}=()" for name in FEATURES)
    assert dict(SECURITY_HEADERS)["Permissions-Policy"] == policy()
    assert page_headers(SimpleNamespace()) == SECURITY_HEADERS


def test_a_feature_a_module_asks_for_opens_for_this_origin_only() -> None:
    value = policy(["microphone"])
    assert "microphone=(self)" in value and "camera=()" in value and "*" not in value


def test_the_manifest_carries_known_features_and_names_unknown_ones() -> None:
    declaration = {"title": "Speech", "panels": PANELS, "permissions": ["Microphone", "teleport"]}
    manifest = build_manifest([("stt", declaration)], known_commands=set())
    (entry,) = manifest["modules"]
    assert entry["permissions"] == ["microphone"]
    assert any("teleport" in issue["message"] for issue in manifest["issues"])
    assert declared("camera") == (["camera"], [])


def test_the_daemon_opens_what_active_modules_asked_for() -> None:
    asked = requested(
        registry(
            stt={"permissions": ["microphone"]},
            cam={"permissions": ["camera", "microphone"]},
            plain={},
        )
    )
    assert asked == (("camera", ("cam",)), ("microphone", ("stt", "cam")))
    server = SimpleNamespace(kdx_ipc=SimpleNamespace(browser_features=asked))
    headers = dict(page_headers(server))
    assert "camera=(self)" in headers["Permissions-Policy"]
    assert "geolocation=()" in headers["Permissions-Policy"]
    assert headers["Content-Security-Policy"] == dict(SECURITY_HEADERS)["Content-Security-Policy"]


def test_status_names_each_open_feature_and_who_asked() -> None:
    assert browser_summary({}) == "camera, microphone, location ... off"
    assert browser_summary({"microphone": ["stt"]}) == "microphone on for stt"
    assert requested(None) == ()
