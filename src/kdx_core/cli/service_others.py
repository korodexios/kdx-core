"""Which services run this project: so a wrong name neither removes nor starts another one."""

from __future__ import annotations

import html
import os
import plistlib
import re
import shlex
import subprocess
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..constants import TAG_ERROR, TAG_NOTE, ExitCode
from . import launchd_plist
from . import systemd_unit as units
from .render import tr, write_line
from .service_name import SERVICE_NAME

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .service import Runner, ServicePlan

MAX_DEFINITION = 256 * 1024
LABEL = "local.kdx."
_TASK_FOLDER = re.compile(r"<WorkingDirectory>(.*?)</WorkingDirectory>", re.DOTALL)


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


def project_of(text: str, platform: str) -> Path | None:
    """Return the folder the service definition *text* works in, None when it names none."""
    folder = ""
    if platform == "windows":
        found = _TASK_FOLDER.search(text)
        folder = html.unescape(found.group(1)).strip() if found else ""
    elif platform == "macos":
        try:
            agent = plistlib.loads(text.encode("utf-8"))
        except Exception:  # plistlib raises whatever the parser below it does
            return None
        folder = str(agent.get("WorkingDirectory") or "") if isinstance(agent, dict) else ""
    else:
        for line in text.splitlines():
            key, _, value = line.strip().partition("=")
            if key.strip() == "WorkingDirectory":
                folder = value.strip().replace("%%", "%")
    return Path(folder) if folder and Path(folder).is_absolute() else None


def other_project(text: str, platform: str, root: Path) -> Path | None:
    """Return the project the definition *text* runs when it is not *root* and still exists.

    A folder that is gone counts as nobody's: a project that was moved keeps the right to
    remove the service it wrote at its old place.
    """
    folder = project_of(text, platform)
    if folder is None or folder == root:
        return None
    try:
        return None if os.path.samefile(folder, root) else folder
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:  # there, and not ours to look into
        return folder


def _registered_text(plan: ServicePlan, run: Runner) -> str:
    """Return the definition now registered under the name of *plan*, or "" without one."""
    try:
        if plan.platform == "windows":  # its file lies in the other project: ask for the task
            answer = run((*plan.status[:4], "/XML"))
            return answer.stdout or "" if answer.returncode == 0 else ""
        if plan.definition_path.stat().st_size > MAX_DEFINITION:
            return ""
        return plan.definition_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, subprocess.SubprocessError):
        return ""


def typed_path(path: Path, windows: bool = os.name == "nt") -> str:
    """Return *path* as a person types it in this host's terminal, quoted when it has to be."""
    return subprocess.list2cmdline([str(path)]) if windows else shlex.quote(str(path))


def refuse_foreign(plan: ServicePlan, root: Path, run: Runner) -> bool:
    """Say so and return True when the name of *plan* belongs to the service of another project."""
    owner = other_project(_registered_text(plan, run), plan.platform, root)
    if owner is None:
        return False
    write_line(
        f"{TAG_ERROR} "
        + tr("{name} runs the project in {path}; nothing was changed", name=plan.name, path=owner)
    )
    name = plan.definition_path.stem.removeprefix(LABEL)
    removal = Registered(name, plan.definition_path, plan.system).removal()
    if removal:
        command = removal.replace("kdx ", f"kdx --home {typed_path(owner)} ", 1)
        write_line(f"{TAG_NOTE} " + tr("to remove it: {command}", command=command))
    return True


def twin(plan: ServicePlan, root: Path) -> list[Registered]:
    """Return the systemd unit of the same name in the other scope when it runs *root*.

    The same name and the same folder are enough here, so a unit written by hand is found too.
    """
    if plan.platform != "linux":
        return []
    folder = units.unit_dir(units.UnitOptions(system=not plan.system), Path.home())
    other = folder / plan.definition_path.name
    try:
        text = other.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    ours = project_of(text, "linux") == root
    return [Registered(other.stem, other, not plan.system)] if ours else []


def but_not(plan: ServicePlan, found: Iterable[Registered]) -> list[Registered]:
    """Return *found*, each once, without the service of *plan* itself."""
    named = {one.definition: one for one in found if one.definition != plan.definition_path}
    return list(named.values())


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


def registered_projects(platform: str, home: Path) -> list[Path]:
    """Return the folders the services of this host work in, each once; none on Windows."""
    options = [units.UnitOptions(system=system) for system in (False, True)]
    places = {
        "linux": [(units.unit_dir(one, home), ".service") for one in options],
        "macos": [(home / "Library" / "LaunchAgents", ".plist")],
    }.get(platform, [])
    found: list[Path] = []

    def note(text: str, _root: Path) -> bool:
        folder = project_of(text, platform)
        if folder is not None and folder not in found:
            found.append(folder)
        return False

    for folder, suffix in places:
        list(_definitions(folder, suffix, note, home))
    return found


def tell(others: Iterable[Registered]) -> None:
    """Name the services that run this project, each with the command that removes it."""
    for other in others:
        write_line(
            f"{TAG_NOTE} "
            + tr("this project is started by {path}", path=other.definition)
            + (f"   {other.removal()}" if other.removal() else "")
        )


def is_known(plan: ServicePlan, run: Runner) -> bool:
    """Return True when the service manager knows the service of *plan*, running or not.

    systemd keeps a unit whose file is gone while it runs or has failed: that one counts. A
    manager that cannot be asked may know it; the removal then says what is wrong with it.
    """
    query = plan.status
    if plan.platform == "linux":
        query = (*query[:-2], "show", "-p", "LoadState", "-p", "ActiveState", query[-1])
    try:
        answer = run(query)
    except (OSError, subprocess.SubprocessError):
        return True
    lines = set((answer.stdout or "").split())
    return answer.returncode == 0 and not {"LoadState=not-found", "ActiveState=inactive"} <= lines


def nothing_to_remove(name: str, others: Sequence[Registered]) -> int:
    """Say that *name* is not registered; an error when *others* run the project instead."""
    if not others:
        write_line(f"{TAG_NOTE} " + tr("{name} was not registered; nothing to remove", name=name))
        return int(ExitCode.SUCCESS)
    write_line(f"{TAG_ERROR} " + tr("{name} is not registered; nothing was changed", name=name))
    tell(others)
    return int(ExitCode.ERROR)


def advise_registration(others: Sequence[Registered], system: bool) -> None:
    """After 'not registered': name the services that run the project, else how to register."""
    if others:
        tell(others)
    elif system:
        write_line(f"{TAG_NOTE} register it with: kdx service install --system")
    else:
        write_line(f"{TAG_NOTE} register it with: kdx service install")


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
