"""What the control plane's own rpc and jobs routes answer; the handler only routes to them."""

from __future__ import annotations

import urllib.parse
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .ipc_paths import JOBS_PATH
from .ipc_wire import PAYLOAD_TOO_LARGE
from .users import Caller

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .ipc import IpcServer


def serve_rpc(handler: Any, ipc: IpcServer, method: str, caller: Caller | None) -> None:
    """Run one delegated command (or start it as a job), and audit how it ended."""
    if method != "POST":
        handler._reply(405, {"error": "rpc expects POST"})
        return
    payload = handler._read_payload()
    if payload is PAYLOAD_TOO_LARGE:
        handler._reply(PAYLOAD_TOO_LARGE, {"error": "request body too large"})
        return
    status, answer = ipc.handle_rpc(payload)
    command = str(payload.get("command") or "") if isinstance(payload, Mapping) else ""
    if status == 202:
        outcome = f"started {answer['job']['id']}"
        command = str(answer["job"].get("command") or command)
    elif status == 200:
        command = str(answer["result"].get("path") or command)
        outcome = f"exit {answer['result'].get('exit_code')}"
    else:
        outcome = f"refused {status}: {answer.get('error', '')}"
    action = "job" if isinstance(payload, Mapping) and payload.get("background") else "rpc"
    args = payload.get("args") if isinstance(payload, Mapping) else None
    address = handler._address()
    ipc.audit_event(action, caller, outcome, command=command, detail=args, address=address)
    handler._reply(status, answer)


def serve_jobs(handler: Any, ipc: IpcServer, method: str, caller: Caller | None) -> None:
    """Answer the jobs, one job by '?id=', or a cancel ({"cancel": id})."""
    if method == "POST":
        if caller is not None and not caller.allows("operator"):
            handler._refuse(ipc, JOBS_PATH, caller, "operator", acting=True)
            return
        payload = handler._read_payload()
        if payload is PAYLOAD_TOO_LARGE:
            handler._reply(PAYLOAD_TOO_LARGE, {"error": "request body too large"})
            return
        job_id = payload.get("cancel") if isinstance(payload, Mapping) else None
        if not job_id:
            handler._reply(400, {"error": 'POST /api/v1/jobs expects {"cancel": "job-N"}'})
            return
        handler._reply(*ipc.handle_cancel(str(job_id)))
        return
    if method != "GET":
        handler._reply(405, {"error": 'jobs expects GET, or POST {"cancel": id}'})
        return
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(handler.path).query)
    handler._reply(*ipc.handle_jobs(str(query.get("id", [""])[0])))
