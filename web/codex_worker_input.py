"""Read the private SDK protocol while watching parent pipe EOF on Windows."""

from __future__ import annotations

import json
import os
import select
import signal
import subprocess
import sys
import time

BACKTEST_STANDBY_READY = b"JSHS_BACKTEST_STANDBY_READY"


def _exit_tree() -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(os.getpid()), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    elif os.getpgrp() == os.getpid():
        os.killpg(os.getpid(), signal.SIGKILL)
    os._exit(1)


def read_commands(commands, *, before_exit=None, on_message=None) -> None:
    def parent_lost() -> None:
        try:
            if before_exit is not None:
                before_exit()
        finally:
            _exit_tree()

    descriptor = sys.stdin.fileno()
    pending = b""
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
        peek.argtypes = [
            wintypes.HANDLE,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.LPVOID,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        peek.restype = wintypes.BOOL
        handle = msvcrt.get_osfhandle(descriptor)
    while True:
        if os.name == "nt":
            available = wintypes.DWORD()
            if not peek(handle, None, 0, None, ctypes.byref(available), None):
                parent_lost()
            if not available.value:
                time.sleep(0.05)
                continue
            length = min(available.value, 4096)
        else:
            if not select.select([descriptor], [], [], 0.1)[0]:
                continue
            length = 4096
        chunk = os.read(descriptor, length)
        if not chunk:
            parent_lost()
        pending += chunk
        if len(pending) > 8 * 1024**2:
            parent_lost()
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            try:
                message = json.loads(line)
                if not isinstance(message, dict):
                    parent_lost()
                if on_message is not None and on_message(message) is False:
                    continue
                commands.put(message)
            except ValueError:
                parent_lost()
