"""``kdx ui layout set --side-list always`` and ``--panel AREA/PANEL --sort waiting_first``.

The terminal twin of the "View" menu above a table that declares ``status``: the same two
choices, kept per person per panel under ``layout.views``.
"""

from __future__ import annotations

from typing import Any

from ...config.ui_fields import SIDE_LISTS
from ...kernel.cli_contract import CliArgument, CliRequest
from ...kernel.i18n import N_
from ...kernel.ui_status_view import SORTS, panel_id

VIEW_ARGS = (
    CliArgument(
        ("--side-list",),
        dest="side_list",
        choices=SIDE_LISTS,
        help=N_("Second menu: hidden while it holds one item (auto), or always there."),
    ),
    CliArgument(
        ("--panel",),
        dest="panel",
        metavar="AREA/PANEL",
        help=N_("The table --highlight and --sort are about."),
    ),
    CliArgument(
        ("--highlight",),
        dest="highlight",
        choices=("on", "off"),
        help=N_("Colour the rows of that table by their state (off by default)."),
    ),
    CliArgument(
        ("--sort",),
        dest="sort",
        choices=SORTS,
        help=N_("Order of that table: original, waiting_first or oldest_first."),
    ),
)


def view_change(request: CliRequest, views: dict[str, Any]) -> dict[str, Any]:
    """Return the ``layout`` change the --panel options ask for (empty when none were given)."""
    panel, highlight, sort = (request.option(name) for name in ("panel", "highlight", "sort"))
    if panel is None:
        if highlight or sort:
            raise ValueError("--highlight and --sort need --panel AREA/PANEL")
        return {}
    name = panel_id(panel)
    if not (highlight or sort):
        raise ValueError(f"--panel needs --highlight on|off or --sort {'|'.join(SORTS)}")
    view = {"highlight": False, "sort": "original", **views.get(name, {})}
    if highlight:
        view["highlight"] = highlight == "on"
    if sort:
        view["sort"] = str(sort)
    # a panel back at its default leaves no entry behind
    return {"views": {name: view if view != {"highlight": False, "sort": "original"} else None}}
