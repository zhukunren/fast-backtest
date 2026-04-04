"""
Shared progress-state helpers for Web background runners.
"""
from __future__ import annotations

import time
from typing import Any, Mapping


def empty_progress(*, current_key: str, include_error: bool = False) -> dict[str, Any]:
    progress = {
        "running": False,
        "total": 0,
        "completed": 0,
        current_key: "",
        "results": [],
        "elapsed_sec": 0.0,
        "start_time": 0.0,
    }
    if include_error:
        progress["error"] = ""
    return progress


def start_progress(
    *,
    total: int,
    current_key: str,
    include_error: bool = False,
) -> dict[str, Any]:
    progress = empty_progress(current_key=current_key, include_error=include_error)
    progress["running"] = True
    progress["total"] = total
    progress["start_time"] = time.time()
    return progress


def snapshot_progress(progress: Mapping[str, Any]) -> dict[str, Any]:
    """Return a polling-safe snapshot detached from the live mutable progress state."""
    out = dict(progress)
    results = out.get("results")
    if isinstance(results, list):
        out["results"] = [dict(item) if isinstance(item, dict) else item for item in results]
    if bool(out.get("running")):
        out["elapsed_sec"] = round(time.time() - float(out.get("start_time", 0.0) or 0.0), 1)
    return out


def finish_progress(progress: dict[str, Any], *, current_key: str) -> dict[str, Any]:
    progress["running"] = False
    progress[current_key] = ""
    progress["elapsed_sec"] = round(time.time() - float(progress.get("start_time", 0.0) or 0.0), 1)
    return progress


__all__ = [
    "empty_progress",
    "finish_progress",
    "snapshot_progress",
    "start_progress",
]
