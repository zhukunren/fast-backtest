"""Resolve the local market input directory for readers and provenance."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_SESSION_LOCAL_DATA_DIR: ContextVar[Path | None] = ContextVar("session_local_data_dir", default=None)


@contextmanager
def local_data_dir_scope(directory: Path | None) -> Iterator[None]:
    """Bind readers that have no explicit config for the lifetime of a session."""
    token = _SESSION_LOCAL_DATA_DIR.set(directory)
    try:
        yield
    finally:
        _SESSION_LOCAL_DATA_DIR.reset(token)


def resolve_local_data_dir(cfg: object | None = None, *, allow_env: bool = True) -> Path | None:
    raw = getattr(getattr(cfg, "paths", None), "local_data_dir", None) or _SESSION_LOCAL_DATA_DIR.get()
    if raw is None and allow_env:
        raw = os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR")
    return Path(raw).expanduser().resolve() if raw else None
