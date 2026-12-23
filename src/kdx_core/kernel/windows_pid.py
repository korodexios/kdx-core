"""Is a process alive? Asked the Windows way: os.kill cannot tell there."""

from __future__ import annotations

STILL_ACTIVE = 259
"""The exit code Windows gives a process that has not ended."""


def pid_alive_windows(pid: int) -> bool:  # pragma: no cover - Windows only
    """Return True when *pid* names a live process, via ``OpenProcess`` and its exit code.

    A process that ended can still be opened while anybody holds a handle of it (its parent,
    a supervisor), so that it opens says nothing yet: only its exit code tells.
    """
    import ctypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    # windll only exists on Windows; getattr keeps mypy quiet on every platform
    # without a platform-conditional type ignore (which would be 'unused' on win32).
    windll = getattr(ctypes, "windll", None)
    if windll is None:  # pragma: no cover - defensive; the win32 branch is never here
        return False
    kernel32 = windll.kernel32
    # A process handle is 64-bit; without an explicit restype ctypes truncates it to a
    # 32-bit int and a live process's handle can read back as zero, marking it dead.
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong(STILL_ACTIVE)
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value == STILL_ACTIVE  # a call that fails leaves it: rather alive than not
    finally:
        kernel32.CloseHandle(handle)


__all__ = ["pid_alive_windows"]
