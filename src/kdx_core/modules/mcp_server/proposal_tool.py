"""The MCP tool 'kdx_proposal_draft': a core proposal written outside the project."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ...cli.proposal import write_proposal
from ...cli.proposal_paths import ProposalDirError, project_name, proposals_dir

DESCRIPTION = (
    "Write a numbered note in this machine's proposal folder (outside the project) when the "
    "kdx core lacks something many projects would need. Nothing is sent and nothing "
    "is committed. Hand it to the owner; they review it and may run 'kdx proposal send NNN'. "
    "A need of this project alone belongs in a module."
)

FIELDS = ("problem", "where", "change", "why", "impact", "workaround", "implementation")
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "Short title of the proposal."},
        "problem": {"type": "string", "description": "What fails or is missing."},
        "where": {"type": "string", "description": "Command, module or file, and the output."},
        "change": {"type": "string", "description": "What the core should do (contract)."},
        "why": {"type": "string", "description": "Which kinds of projects need it."},
        "impact": {"type": "string", "description": "API, config keys, compatibility."},
        "workaround": {"type": "string", "description": "What the project does meanwhile."},
        "implementation": {"type": "string", "description": "none, or a branch/fork link."},
    },
    "required": ["title", "problem", "change", "why"],
    "additionalProperties": False,
}


def draft_proposal(
    context: Any, values: Mapping[str, Any], fields: Iterable[str]
) -> tuple[str, dict[str, Any] | None, bool]:
    """Write the proposal named by *values*; return the tool result (text, data, is_error)."""
    root = Path(context.paths.root)
    sections = {key: str(values.get(key) or "") for key in fields}
    try:
        directory = proposals_dir(root, context.config)
        number, path = write_proposal(
            directory, str(values.get("title") or ""), sections, project_name(root, context.config)
        )
    except ProposalDirError as exc:
        return (str(exc), None, True)
    text = (
        f"Proposal {number} saved to {path}. Nothing was sent. Tell the owner: they can "
        f"read it with 'kdx proposal show {number}' and send it with "
        f"'kdx proposal send {number}'."
    )
    return (text, {"number": number, "file": str(path), "sent": False}, False)
