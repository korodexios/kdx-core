"""A Windows job object: a child and everything it starts, held together until the caller ends it.

Windows has no process group that can be ended, and the parent ids lead nowhere once a process in
between is gone; that is every time, because ``python.exe`` of a virtual environment only starts
the real one. A job keeps all of them. The child is created suspended (:data:`SUSPENDED`), put into
the job and only then let run, so nothing it starts can be missed.
"""

from __future__ import annotations

import contextlib
import subprocess
import sys
from typing import Any, Final

SUSPENDED: Final[int] = 0x4 if sys.platform == "win32" else 0
"""The Popen creation flag for a child that waits for :func:`gather`."""


class Job:
    """The handle of one job; :meth:`close` lets what is left in it live on."""

    def __init__(self, kernel: Any, handle: int) -> None:
        self._kernel = kernel
        self._handle = handle

    def end(self) -> None:
        """End every process of the job at once."""
        self._kernel.TerminateJobObject(self._handle, 1)

    def close(self) -> None:
        """Give the handle back."""
        self._kernel.CloseHandle(self._handle)


def gather(process: subprocess.Popen[Any], wanted: bool = True) -> Job | None:
    """Put the suspended *process* into a new job and let it run.

    None when it is not *wanted* (the child was not suspended then), or where there are no jobs.
    """
    job = None
    if wanted and sys.platform == "win32":  # folded away by the type checker elsewhere
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        kernel.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        child = int(process._handle)  # type: ignore[attr-defined]
        try:
            handle = kernel.CreateJobObjectW(None, None)
            if handle:
                job = Job(kernel, handle)
                if not kernel.AssignProcessToJobObject(handle, child):
                    job.close()
                    job = None
        finally:
            resume = ctypes.WinDLL("ntdll").NtResumeProcess
            resume.argtypes = (wintypes.HANDLE,)
            if resume(child) != 0:  # it would wait for ever: say so by its exit instead
                with contextlib.suppress(OSError):
                    process.kill()
    return job


__all__ = ["SUSPENDED", "Job", "gather"]
