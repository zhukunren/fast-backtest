"""Shared loading and versioned paths for optional Windows-native kernels."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from pathlib import Path

from core.runtime.artifact_paths import cache_root


def windows_kernel_path(source: str, filename: str) -> Path:
    revision = hashlib.sha256(source.encode("ascii")).hexdigest()[:20]
    return cache_root() / "native-kernels" / "win-amd64" / revision / filename


def load_windows_kernel(path: Path, symbol: str, argument_types: Sequence[type]) -> Callable[..., None] | None:
    import ctypes

    try:
        library = ctypes.CDLL(str(path.resolve()))
        abi = getattr(library, f"{symbol}_abi")
        abi.argtypes = []
        abi.restype = ctypes.c_int
        if abi() != 1:
            return None
        kernel = getattr(library, symbol)
    except (OSError, AttributeError):
        return None
    kernel.argtypes = list(argument_types)
    kernel.restype = None
    return kernel
