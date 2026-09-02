"""Immutable worker ownership handle for Web task progress."""
from __future__ import annotations

import copy
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol

from web.progress_state import cancel_progress, finish_progress, snapshot_progress


class TaskLeaseState(Protocol):
    _current_key: str

    def _checkpoint_lease(self, lease: "TaskLease") -> None: ...

    def _mutate_lease(
        self,
        lease: "TaskLease",
        transform: Callable[[dict[str, Any]], None],
    ) -> dict[str, Any]: ...

    def _replace_lease(self, lease: "TaskLease", progress: Mapping[str, Any]) -> None: ...

    def _reset_lease(self, lease: "TaskLease", *, deep: bool) -> dict[str, Any]: ...

    def _stop_heartbeat(self, lease: "TaskLease") -> None: ...

    def _clear_thread_lease(self, lease: "TaskLease") -> None: ...


@dataclass(frozen=True)
class TaskLease:
    """Immutable ownership handle for one background task execution."""

    _state: TaskLeaseState = field(repr=False, compare=False)
    task_id: str
    _owner_token: str = field(repr=False, compare=False)
    _heartbeat_stop: threading.Event = field(repr=False, compare=False)

    def checkpoint(self) -> None:
        self._state._checkpoint_lease(self)

    def set_current(self, current: str) -> None:
        self._state._mutate_lease(self, lambda progress: progress.__setitem__(self._state._current_key, current))

    def append_result(self, result: Any, *, deep: bool = False) -> None:
        item = copy.deepcopy(result) if deep else result

        def _append(progress: dict[str, Any]) -> None:
            progress.setdefault("results", []).append(item)
            progress["completed"] = int(progress.get("completed", 0) or 0) + 1

        self._state._mutate_lease(self, _append)

    def update_metadata(self, **values: Any) -> None:
        self._state._mutate_lease(self, lambda progress: progress.update(values))

    def replace(self, progress: Mapping[str, Any]) -> None:
        self._state._replace_lease(self, progress)

    def finish(self, *, deep: bool = False) -> dict[str, Any]:
        payload = self._state._mutate_lease(self, lambda progress: finish_progress(progress, current_key=self._state._current_key))
        self._state._stop_heartbeat(self)
        self._state._clear_thread_lease(self)
        return copy.deepcopy(payload) if deep else snapshot_progress(payload)

    def cancel(self, *, reason: str = "", deep: bool = False) -> dict[str, Any]:
        payload = self._state._mutate_lease(self, lambda progress: cancel_progress(progress, current_key=self._state._current_key, reason=reason))
        self._state._stop_heartbeat(self)
        self._state._clear_thread_lease(self)
        return copy.deepcopy(payload) if deep else snapshot_progress(payload)

    def reset(self, *, deep: bool = False) -> dict[str, Any]:
        return self._state._reset_lease(self, deep=deep)


__all__ = ["TaskLease", "TaskLeaseState"]
