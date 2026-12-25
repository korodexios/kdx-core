"""What the statistics answer over HTTP: the console, a page after a click, the debug record."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ...kernel.ipc import IpcRequest, IpcRoute

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .module import InsightsModule

INSIGHTS_PATH = "/api/v1/insights"
POST = ("POST",)


def _checked(answer: Callable[[Any], Any]) -> Callable[[IpcRequest], Any]:
    """Return a handler of the body; what is wrong with it is told with 400."""

    def handle(request: IpcRequest) -> Any:
        try:
            return answer(request.payload)
        except ValueError as exc:
            return 400, {"error": str(exc)}

    return handle


def insights_routes(module: InsightsModule) -> tuple[IpcRoute, ...]:
    """Return the routes of *module*."""
    name = module.name
    return (
        IpcRoute(
            path=INSIGHTS_PATH,
            handler=lambda _request: module.view(),
            role="admin",
            module=name,
            summary="what was used, how long it took and how it ended, by week",
        ),
        IpcRoute(
            path=f"{INSIGHTS_PATH}/message",
            handler=_checked(module.message),
            methods=POST,
            module=name,
            summary="a message in one's own words: its preview, and with send its sending",
        ),
        IpcRoute(
            path=f"{INSIGHTS_PATH}/page",
            handler=_checked(
                lambda payload: {"counted": module.page(payload), "on": module.counting}
            ),
            methods=POST,
            role="viewer",
            module=name,
            summary="what a page reports after a click; only names the project knows count",
        ),
        IpcRoute(
            path=f"{INSIGHTS_PATH}/steps",
            handler=lambda _request: {"steps": module.steps()},
            role="admin",
            module=name,
            summary="the debug record of this machine, the oldest step first",
        ),
    )
