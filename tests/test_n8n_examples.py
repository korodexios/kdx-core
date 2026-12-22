"""The n8n example workflows stay importable and match what docs/N8N.md tells people.

They were run against n8n 1.123.104 and a live daemon; this keeps them from drifting:
every connection names a node that exists, the HTTP nodes call real control-plane routes
with the named credential, and no secret or token is committed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kdx_core.kernel.ipc_wire import ROUTES

EXAMPLES = Path(__file__).resolve().parent.parent / "docs" / "examples" / "n8n"
FILES = sorted(EXAMPLES.glob("*.json"))


def test_both_examples_are_there() -> None:
    assert [path.name for path in FILES] == ["kdx-events-to-n8n.json", "n8n-calls-kdx.json"]


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_a_workflow_is_well_formed_and_holds_no_secret(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    workflow = json.loads(text)
    names = {node["name"] for node in workflow["nodes"]}
    assert len(names) == len(workflow["nodes"])
    for source, outputs in workflow["connections"].items():
        assert source in names
        for branch in outputs["main"]:
            assert all(link["node"] in names for link in branch)
    assert "Bearer " not in text and "lab-webhook-secret" not in text
    for node in workflow["nodes"]:
        if node["type"] == "n8n-nodes-base.httpRequest":
            route = node["parameters"]["url"].split("18123", 1)[1].split("?", 1)[0]
            assert route in ROUTES or route == "/api/v1/webhooks/inbound", route
            assert node["credentials"]["httpHeaderAuth"]["name"] == "kdx operator token"


def test_the_guide_names_what_the_test_run_needed() -> None:
    guide = (EXAMPLES.parent.parent / "N8N.md").read_text(encoding="utf-8")
    for needed in (
        "NODE_FUNCTION_ALLOW_BUILTIN=crypto",
        "kdx operator token",
        "CHANGE-ME-to-modules.webhooks.secret",
        "/webhook/kdx-events",
    ):
        assert needed in guide, needed
    verify = json.loads((EXAMPLES / "kdx-events-to-n8n.json").read_text(encoding="utf-8"))
    code = next(node for node in verify["nodes"] if node["type"] == "n8n-nodes-base.code")
    assert "timingSafeEqual" in code["parameters"]["jsCode"]
    assert "CHANGE-ME-to-modules.webhooks.secret" in code["parameters"]["jsCode"]
