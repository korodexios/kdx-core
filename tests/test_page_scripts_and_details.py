"""A page without a build downloads a file; a row's details show times; the page has an icon."""

from __future__ import annotations

from pathlib import Path

from kdx_core.kernel import ui_manifest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "src/kdx_core/modules/web_console/static"


def test_the_client_hands_over_a_file() -> None:
    client = (STATIC / "client.js").read_text(encoding="utf-8")
    body = client.split("export async function file(path)", 1)[1].split("\n}\n", 1)[0]
    assert "await request(path)" in body  # the same token and the same rule for a refused one
    assert "Content-Disposition" in body and "blob" in body
    assert "refusal(" in body


def test_a_detail_field_may_be_a_time_or_code() -> None:
    assert {"time", "code"} <= set(ui_manifest.DETAIL_KINDS)
    detail = (STATIC / "shell-detail.js").read_text(encoding="utf-8")
    assert 'kind === "code"' in detail


def test_the_details_of_a_row_are_scrolled_into_view() -> None:
    shell = (STATIC / "shell.js").read_text(encoding="utf-8")
    opened = shell.split('text: "Details"', 1)[1].split("catch (error)", 1)[0]
    assert 'detail.scrollIntoView({ block: "nearest" })' in opened


def test_the_console_names_its_icon() -> None:
    page = (STATIC / "shell.html").read_text(encoding="utf-8")
    assert '<link rel="icon" type="image/svg+xml" href="icon.svg">' in page
    assert (STATIC / "icon.svg").read_text(encoding="utf-8").startswith("<svg ")


def test_the_documented_import_of_said_is_the_function() -> None:
    from kdx_core.said import said

    assert said("{path} is a file", path="a") == "a is a file"
    line = "from kdx_core.said import said"
    for name in ("TRANSLATING.md", "AGENTS_GUIDE.md"):
        assert line in (ROOT / "docs" / name).read_text(encoding="utf-8"), name
