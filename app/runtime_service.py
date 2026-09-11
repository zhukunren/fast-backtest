"""Process-owned resident runtime services shared by embedded callers."""
from __future__ import annotations

import atexit
from threading import RLock

from .runtime_host import RuntimeHost


_lock = RLock()
_host: RuntimeHost | None = None


def get_runtime_host() -> RuntimeHost:
    """Return the one embedded host for the current application process."""

    global _host
    with _lock:
        if _host is None or _host.closed:
            _host = RuntimeHost()
        return _host


def close_runtime_host() -> None:
    global _host
    with _lock:
        host = _host
        _host = None
    if host is not None:
        host.close()


atexit.register(close_runtime_host)


__all__ = ["close_runtime_host", "get_runtime_host"]
