"""Filesystem revisions for reusing a process-local snapshot verification."""

from __future__ import annotations

import ctypes
import os
from functools import lru_cache
from pathlib import Path


class _WindowsBasicInfo(ctypes.Structure):
    _fields_ = [
        ("creation_time", ctypes.c_int64),
        ("access_time", ctypes.c_int64),
        ("write_time", ctypes.c_int64),
        ("change_time", ctypes.c_int64),
        ("attributes", ctypes.c_uint32),
    ]


@lru_cache(maxsize=1)
def _windows_file_info():
    from ctypes import wintypes

    query = ctypes.WinDLL("kernel32", use_last_error=True).GetFileInformationByHandleEx
    query.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    query.restype = wintypes.BOOL
    return query


def _windows_change_time(path: Path) -> int | None:
    import msvcrt

    with path.open("rb") as stream:
        handle = msvcrt.get_osfhandle(stream.fileno())
        info = _WindowsBasicInfo()
        if _windows_file_info()(handle, 0, ctypes.byref(info), ctypes.sizeof(info)):
            return int(info.change_time) or None
    return None


def file_revision(path: Path) -> tuple[int, ...] | None:
    try:
        status = path.stat()
        if not status.st_ino:
            return None
        # On Windows st_ctime describes creation, so it cannot invalidate a
        # receipt when a write is followed by a restored modification time.
        change_time = _windows_change_time(path) if os.name == "nt" else status.st_ctime_ns
    except OSError:
        return None
    if change_time is None:
        return None
    return (status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns, change_time)
