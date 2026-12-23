"""The processes a Windows process started, found after it has ended itself.

``taskkill /T`` walks the tree from a process that is still there. When a child is gone and what
it started is not, only the parent id each process keeps leads back to it. The caller still holds
the child's handle, so Windows has not given its id to anybody else; an older process whose own
parent once had that id is told apart by its age.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable
from typing import NamedTuple

_SNAP_PROCESS = 0x2


class Known(NamedTuple):
    """One process of the table: its id, and the id of the process that started it."""

    pid: int
    parent: int


def descendants(
    table: Iterable[Known], root: int, born: float, created_at: Callable[[int], float | None]
) -> list[int]:
    """Return every process below *root*, parents first; one older than its parent is not its child.

    *born* is when *root* was created. A process whose age cannot be read is left out: what may
    be somebody else's is never ended.
    """
    below: dict[int, list[int]] = {}
    for item in table:
        below.setdefault(item.parent, []).append(item.pid)
    found: list[int] = []
    waiting = [(root, born)]
    while waiting:
        parent, since = waiting.pop(0)
        for pid in below.get(parent, ()):
            created = created_at(pid)
            if pid != root and pid not in found and created is not None and created >= since:
                found.append(pid)
                waiting.append((pid, created))
    return found


def process_table() -> list[Known]:
    """Return every process of the machine (Windows; an empty list elsewhere)."""
    found: list[Known] = []
    if sys.platform == "win32":  # folded away by the type checker on other platforms
        import ctypes
        from ctypes import wintypes

        class Entry(ctypes.Structure):
            _fields_ = (
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            )

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
        for walk in (kernel.Process32FirstW, kernel.Process32NextW):
            walk.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        snapshot = kernel.CreateToolhelp32Snapshot(_SNAP_PROCESS, 0)
        if snapshot in (None, ctypes.c_void_p(-1).value):
            return found
        try:
            entry = Entry()
            entry.dwSize = ctypes.sizeof(Entry)
            more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                found.append(Known(int(entry.th32ProcessID), int(entry.th32ParentProcessID)))
                more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel.CloseHandle(snapshot)
    return found


__all__ = ["Known", "descendants", "process_table"]
