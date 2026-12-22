"""Supply-chain rules for a seeded web app: install what the lockfile pins, audit what it pins.

A ``package.json`` with caret ranges installs whatever the registry serves that day. Once a
lockfile exists, every install - ``kdx ui test --install`` and the seeded CI job - must install
exactly that (``npm ci``, ``--frozen-lockfile``), and the CI job runs the package manager's
audit at ``high``. Without a lockfile the first install writes one and asks for it to be
committed. Nothing here runs a package manager; it only says which command to run.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .ui_app import APP_TIERS

if TYPE_CHECKING:
    from .init_project import ProjectTemplate

LOCKFILES: dict[str, tuple[str, ...]] = {
    "npm": ("package-lock.json",),
    "pnpm": ("pnpm-lock.yaml",),
    "bun": ("bun.lock", "bun.lockb"),
}
FROZEN_INSTALL: dict[str, tuple[str, ...]] = {
    "npm": ("ci",),
    "pnpm": ("install", "--frozen-lockfile"),
    "bun": ("install", "--frozen-lockfile"),
}
AUDIT: dict[str, str] = {
    "npm": "npm audit --audit-level=high",
    "pnpm": "pnpm audit --audit-level high",
    "bun": "bun audit --audit-level=high",
}
"""The package manager's own audit, failing on a high or critical advisory."""


def lockfile(web: Path, manager: str) -> Path | None:
    """Return the lockfile *manager* keeps in *web*, or None when there is none yet."""
    for name in LOCKFILES.get(manager, ()):
        if (Path(web) / name).is_file():
            return Path(web) / name
    return None


def install_args(manager: str, web: Path) -> list[str]:
    """Return the install arguments: frozen to the lockfile when one exists."""
    if lockfile(web, manager) is not None:
        return list(FROZEN_INSTALL[manager])
    return ["install"]


def commit_hint(manager: str, web: Path) -> str:
    """Return the reminder to commit the lockfile a first install wrote, or ''."""
    written = lockfile(web, manager)
    if written is None:
        return ""
    return f" (wrote web/{written.name}: commit it, later installs keep to it)"


def _install_script(manager: str) -> list[str]:
    """Return the CI install step: frozen with a lockfile, else install with a warning."""
    names = LOCKFILES[manager]
    test = " || ".join(f"[ -f {name} ]" for name in names)
    warning = f"::warning::no lockfile: commit web/{names[0]} so CI installs what you tested"
    return [
        "      - run: |",
        f"          if {test}; then",
        f"            {' '.join((manager, *FROZEN_INSTALL[manager]))}",
        "          else",
        f'            echo "{warning}"',
        f"            {manager} install",
        "          fi",
    ]


def ci_tail(project: ProjectTemplate) -> list[str]:
    """Return the end of the seeded CI workflow: the web app's job when it has an app tier."""
    if project.ui not in APP_TIERS:
        return [""]
    return ["", *ci_job_lines(project.pm)]


def ci_job_lines(manager: str) -> list[str]:
    """Return the seeded CI job for the web app: lockfile install, then the audit."""
    setup = {
        "npm": [],
        "pnpm": ["      - run: npm install --global pnpm"],
        "bun": ["      - uses: oven-sh/setup-bun@v2"],
    }[manager]
    return [
        "  web:",
        "    name: web app (lockfile install, dependency audit)",
        "    runs-on: ubuntu-latest",
        "    timeout-minutes: 15",
        "    defaults:",
        "      run:",
        "        working-directory: web",
        "    steps:",
        "      - uses: actions/checkout@v4",
        "      - uses: actions/setup-node@v4",
        "        with:",
        "          node-version: 22",
        *setup,
        *_install_script(manager),
        f"      - run: {AUDIT[manager]}",
        "",
    ]
