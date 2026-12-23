"""Where 'kdx locale' may write: a catalogue of the project, never the installed core's.

The default message domain is the core's own. In a project that meant rewriting files inside
site-packages: lost at the next sync, and through uv's hard links the damage reached the
cache and every later environment made from it.
"""

from __future__ import annotations

from pathlib import Path

from ..constants import TAG_ERROR, TAG_NOTE
from ..fsio import atomic_write_text
from ..kernel.cli_contract import CliRequest
from ..kernel.i18n import CORE_DOMAIN, project_domains
from .render import tr, write_line

INSTALLED = ("site-packages", "dist-packages")


def chosen_domain(request: CliRequest) -> str:
    """Return --domain, else the project's own domain, else the chassis'."""
    named = str(request.option("domain", "") or "")
    own = project_domains(request.context.paths.extra_module_dirs)
    return named or (own[0][0] if own else CORE_DOMAIN)


def may_write(directory: Path, domain: str, known: list[str]) -> bool:
    """Return whether the catalogues in *directory* are source files; say why not."""
    if not any(part in INSTALLED for part in directory.resolve().parts):
        return True
    others = ", ".join(name for name in known if name != domain) or "-"
    write_line(
        f"{TAG_ERROR} "
        + tr("the catalogue of {name} belongs to an installed package", name=repr(domain))
    )
    write_line(
        f"{TAG_NOTE} "
        + tr("name a domain of this project with --domain; known: {known}", known=others)
    )
    return False


def save(path: Path, text: str) -> None:
    """Write a catalogue by a rename: a hard-linked copy elsewhere keeps its old content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, text)
