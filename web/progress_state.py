"""
Shared progress-state helpers for Web background runners.
"""
from __future__ import annotations

import time
import threading
import copy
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


class ProgressState:
    """Own mutable background-run progress for one Web runner."""

    def __init__(self, *, current_key: str, include_error: bool = False) -> None:
        self._current_key = current_key
        self._include_error = include_error
        self._lock = threading.Lock()
        self._progress = empty_progress(current_key=current_key, include_error=include_error)

    def empty(self) -> dict[str, Any]:
        return empty_progress(current_key=self._current_key, include_error=self._include_error)

    def snapshot(self, *, deep: bool = False) -> dict[str, Any]:
        with self._lock:
            if deep:
                out = copy.deepcopy(self._progress)
                if bool(out.get("running")):
                    out["elapsed_sec"] = round(time.time() - float(out.get("start_time", 0.0) or 0.0), 1)
                return out
            return snapshot_progress(self._progress)

    def is_running(self) -> bool:
        with self._lock:
            return bool(self._progress["running"])

    def reset(self, *, deep: bool = False) -> dict[str, Any]:
        with self._lock:
            self._progress = self.empty()
            return copy.deepcopy(self._progress) if deep else snapshot_progress(self._progress)

    def replace(self, progress: Mapping[str, Any]) -> None:
        with self._lock:
            self._progress = dict(progress)
            results = self._progress.get("results")
            if isinstance(results, list):
                self._progress["results"] = list(results)

    def start(self, *, total: int) -> bool:
        with self._lock:
            if self._progress["running"]:
                return False
            self._progress = start_progress(
                total=total,
                current_key=self._current_key,
                include_error=self._include_error,
            )
            return True

    def set_current(self, current: str) -> None:
        with self._lock:
            self._progress[self._current_key] = current

    def append_result(self, result: Any, *, deep: bool = False) -> None:
        with self._lock:
            item = copy.deepcopy(result) if deep else result
            self._progress["results"].append(item)
            self._progress["completed"] += 1

    def finish(self, *, deep: bool = False) -> dict[str, Any]:
        with self._lock:
            finish_progress(self._progress, current_key=self._current_key)
            return copy.deepcopy(self._progress) if deep else snapshot_progress(self._progress)


__all__ = [
    "ProgressState",
    "empty_progress",
    "finish_progress",
    "snapshot_progress",
    "start_progress",
]
