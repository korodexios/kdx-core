"""The command groups that need nothing but the project folder."""

from __future__ import annotations

from ..kernel.cli_contract import CliCommand
from .agents import agents_command
from .brief import brief_command
from .container_doctor import container_command
from .conventions import conventions_command
from .db import db_command
from .docs_sync import docs_command
from .guide import guide_command
from .language import locale_command
from .limiter import limiter_command
from .playbook import playbook_command
from .proposal import proposal_command
from .reset import reset_command
from .service import service_command
from .txn import txn_command


def tool_commands() -> tuple[CliCommand, ...]:
    """Return the command groups that need nothing but the project folder."""
    return (
        service_command(),
        locale_command(),
        playbook_command(),
        guide_command(),
        agents_command(),
        conventions_command(),
        docs_command(),
        brief_command(),
        proposal_command(),
        reset_command(),
        txn_command(),
        limiter_command(),
        db_command(),
        container_command(),
    )


__all__ = ["tool_commands"]
