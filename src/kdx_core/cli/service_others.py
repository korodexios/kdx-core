"""Which services run this project: so a wrong name neither removes nor starts another one."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..constants import TAG_ERROR, TAG_NOTE
from . import launchd_plist
from . import systemd_unit as units
from .render import tr, write_line
from .service_name import SERVICE_NAME

MAX_DEFINITION = 256 * 1024
LABEL = "local.kdx."


@dataclass(frozen=True, slots=True)
class Registered:
    """One service that runs the project."""

    name: str
    definition: Path
    system: bool = False

    def removal(self) -> str:
        """Return the command that removes it, or "" when 'kdx service' cannot name it."""
        if not SERVICE_NAME.fullmatch(self.name):
            return ""
        return f"kdx service uninstall --service {self.name}" + (" --system" if self.system else "")


def _definitions(
    folder: Path, suffix: str, ours: Callable[[str, Path], bool], root: Path
) -> Iterator[Path]:
    """Yield the files of *folder* that run *root*; what cannot be read is passed over."""
    try:
        files = sorted(folder.glob(f"*{suffix}"))
    except OSError:
        return
    for path in files:
        try:
            if not path.is_file() or path.stat().st_size > MAX_DEFINITION:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if ours(text, root):
            yield path


def services_of(
    root: Path, platform: str, home: Path, state_dir: Path, answers: Callable[[str], bool]
) -> list[Registered]:
    """Return the services that run the project in *root*.

    Windows keeps its tasks out of reach of a plain read, so there *answers* asks the Task
    Scheduler about each definition the project itself wrote.
    """
    if platform == "windows":
        written = sorted((state_dir / "service").glob("*.xml"))
        return [Registered(path.stem, path) for path in written if answers(path.stem)]
    if platform == "macos":
        agents = home / "Library" / "LaunchAgents"
        found = _definitions(agents, ".plist", launchd_plist.runs_project, root)
        # Without our label the name stays whole: its dots are no service name, so no command.
        return [Registered(path.stem.removeprefix(LABEL), path) for path in found]
    return [
        Registered(path.stem, path, system)
        for system in (False, True)
        for path in _definitions(
            units.unit_dir(units.UnitOptions(system=system), home),
            ".service",
            units.runs_project,
            root,
        )
    ]


def tell(others: Iterable[Registered]) -> None:
    """Name the services that run this project, each with the command that removes it."""
    for other in others:
        write_line(
            f"{TAG_NOTE} "
            + tr("this project is started by {path}", path=other.definition)
            + (f"   {other.removal()}" if other.removal() else "")
        )


def refuse_wrong_name(name: str, others: Sequence[Registered]) -> None:
    """Say that *name* is not registered while *others* are, and that nothing was changed."""
    write_line(f"{TAG_ERROR} " + tr("{name} is not registered; nothing was changed", name=name))
    tell(others)


def state_line(platform: str, detail: str) -> str:
    """Return the service manager's word for the state, out of its answer *detail*."""
    if platform == "windows":
        for line in detail.splitlines():
            key, _, value = line.partition(":")
            if key.strip().lower() == "status":
                return value.strip() or "registered"
        return "registered"
    first = detail.splitlines()[0].strip() if detail else ""
    return first or "registered"
