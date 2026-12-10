"""Process opt-in for sharing optional numeric kernels between run-scoped runtimes."""

from __future__ import annotations

from collections.abc import Callable
from threading import Lock
from typing import TypeVar, cast

_Kernel = TypeVar("_Kernel")
_lock = Lock()
_shared_dispatchers: dict[Callable[[bool], object], object] | None = None


def enable_shared_jit_dispatchers() -> None:
    """Share subsequent compilations in memory for the lifetime of this worker."""
    global _shared_dispatchers
    with _lock:
        if _shared_dispatchers is None:
            _shared_dispatchers = {}


def jit_disk_cache_enabled() -> bool:
    """Local runtimes use Numba's disk cache until sharing is requested."""
    return _shared_dispatchers is None


def resolve_jit_dispatcher(compile_kernel: Callable[[bool], _Kernel]) -> _Kernel:
    """Resolve once per compiler in shared mode, including an unavailable kernel."""
    shared = _shared_dispatchers
    if shared is None:
        return compile_kernel(True)
    with _lock:
        if compile_kernel not in shared:
            shared[compile_kernel] = compile_kernel(False)
        return cast(_Kernel, shared[compile_kernel])
