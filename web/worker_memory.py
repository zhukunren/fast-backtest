"""Memory measurements for bounded Web workers."""

from __future__ import annotations

import os

_WINDOWS = os.name == "nt"


def available_memory_bytes() -> int | None:
    try:
        import psutil

        return max(0, int(psutil.virtual_memory().available))
    except Exception:
        return None


def _windows_available_commit_bytes() -> int:
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_uint32),
            ("memory_load", ctypes.c_uint32),
            ("total_physical", ctypes.c_uint64),
            ("available_physical", ctypes.c_uint64),
            ("commit_limit", ctypes.c_uint64),
            ("available_commit", ctypes.c_uint64),
            ("total_virtual", ctypes.c_uint64),
            ("available_virtual", ctypes.c_uint64),
            ("available_extended_virtual", ctypes.c_uint64),
        ]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    query = ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx
    query.argtypes = [ctypes.POINTER(MemoryStatus)]
    query.restype = ctypes.c_int
    if not query(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    # ullAvailPageFile is available commit, not the pagefile's free disk space:
    # https://learn.microsoft.com/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex
    return int(status.available_commit)


def available_commit_bytes() -> int | None:
    """Return measurable Windows commit headroom; unknown uses physical admission."""
    if not _WINDOWS:
        return None
    try:
        return max(0, _windows_available_commit_bytes())
    except (OSError, ValueError, OverflowError):
        return None
