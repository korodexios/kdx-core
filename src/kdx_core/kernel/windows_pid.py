"""Is a process alive? Asked the Windows way: os.kill cannot tell there."""

from __future__ import annotations


def pid_alive_windows(pid: int) -> bool:  # pragma: no cover - Windows only
    """Return True when *pid* names a live process, via ``OpenProcess``."""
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
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        return True
    finally:
        kernel32.CloseHandle(handle)


__all__ = ["pid_alive_windows"]
