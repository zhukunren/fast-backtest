"""Immutable worker ownership handle for Web task progress."""

from __future__ import annotations

import copy
import logging
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from sqlite3 import Connection
from typing import Any, Callable, Mapping, Protocol

from web.progress_state import cancel_progress, finish_progress, snapshot_progress

_LOGGER = logging.getLogger(__name__)


class TaskOwnershipError(RuntimeError):
    """Raised when a stale worker tries to mutate a task it no longer owns."""


class WorkerConnectionLost(RuntimeError):
    """The current owner must fail its task after reaping disconnected workers."""


@dataclass(frozen=True)
class TaskLeaseBinding:
    """Serializable ownership needed to attach an owned worker process."""

    state_db: Path
    state_key: str
    current_key: str
    lease_timeout_sec: float
    task_id: str
    owner_token: str = field(repr=False)


class TaskLeaseState(Protocol):
    _current_key: str

    def _checkpoint_lease(self, lease: "TaskLease") -> dict[str, Any]: ...

    def _read_owned_lease(self, lease: "TaskLease", connection: Connection) -> dict[str, Any]: ...

    def _mutate_lease(self, lease: "TaskLease", transform: Callable[[dict[str, Any]], None]) -> dict[str, Any]: ...

    def _replace_lease(self, lease: "TaskLease", progress: Mapping[str, Any]) -> None: ...

    def _reset_lease(self, lease: "TaskLease", *, deep: bool) -> dict[str, Any]: ...

    def _stop_heartbeat(self, lease: "TaskLease") -> None: ...

    def _clear_thread_lease(self, lease: "TaskLease") -> None: ...

    def export_worker_binding(self, lease: "TaskLease") -> TaskLeaseBinding: ...


@dataclass(frozen=True)
class TaskLease:
    """Immutable ownership handle for one background task execution."""

    _state: TaskLeaseState = field(repr=False, compare=False)
    task_id: str
    _owner_token: str = field(repr=False, compare=False)
    _heartbeat_stop: threading.Event = field(repr=False, compare=False)

    def checkpoint(self) -> None:
        self._state._checkpoint_lease(self)

    def checkpoint_progress(self) -> dict[str, Any]:
        """Return the owned task state from the same transaction that renews this lease."""
        return self._state._checkpoint_lease(self)

    def read_owned(self, connection: Connection) -> dict[str, Any]:
        """Check ownership while the caller holds the task database transaction."""
        return self._state._read_owned_lease(self, connection)

    def matches_owner(self, task_id: str, owner_token: str) -> bool:
        """Match an already checked task record to this lease identity."""
        return self.task_id == task_id and self._owner_token == owner_token

    def worker_binding(self) -> TaskLeaseBinding:
        return self._state.export_worker_binding(self)

    def stop_heartbeat(self) -> None:
        self._state._stop_heartbeat(self)

    def mutate(self, transform: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        """Apply a domain update atomically while this worker still owns the task."""
        return self._state._mutate_lease(self, transform)

    def set_current(self, current: str) -> None:
        self.mutate(lambda progress: progress.__setitem__(self._state._current_key, current))

    def append_result(self, result: Any, *, deep: bool = False) -> None:
        item = copy.deepcopy(result) if deep else result

        def _append(progress: dict[str, Any]) -> None:
            progress.setdefault("results", []).append(item)
            progress["completed"] = int(progress.get("completed", 0) or 0) + 1

        self.mutate(_append)

    def update_metadata(self, **values: Any) -> None:
        self.mutate(lambda progress: progress.update(values))

    def publish(self, action: Callable[[], Any], *, failure: bool = False) -> Any:
        """Run one externally visible publication while this lease is current.

        ``_mutate_lease`` validates owner identity inside the SQLite write
        transaction.  Keeping the action inside that transaction makes the
        owner check and pointer/file publication one ordered operation.
        """

        if not callable(action):
            raise TypeError("task publication action must be callable")
        result: list[Any] = []

        def _publish(_progress: dict[str, Any]) -> None:
            if _progress.get("cancellation_requested"):
                raise TaskOwnershipError("task cancellation requested; publication denied")
            if _progress.get("worker_connection_lost") and not failure:
                raise WorkerConnectionLost("worker control connection lost; publication denied")
            result.append(action())

        try:
            self.mutate(_publish)
        except Exception:
            if not result:
                raise
            # This mutation only renews the lease. A SQLite failure after the
            # external action returned cannot undo its completed publication.
            _LOGGER.warning("Could not renew task lease after publication for %s", self.task_id, exc_info=True)
        return result[0]

    def replace(self, progress: Mapping[str, Any]) -> None:
        self._state._replace_lease(self, progress)

    def _finish_progress(self, transform: Callable[[dict[str, Any]], None], *, deep: bool) -> dict[str, Any]:
        payload = self.mutate(transform)
        self._state._stop_heartbeat(self)
        self._state._clear_thread_lease(self)
        return copy.deepcopy(payload) if deep else snapshot_progress(payload)

    def finish(self, *, deep: bool = False) -> dict[str, Any]:
        return self._finish_progress(
            lambda progress: finish_progress(progress, current_key=self._state._current_key), deep=deep
        )

    def cancel(self, *, reason: str = "", deep: bool = False) -> dict[str, Any]:
        return self._finish_progress(
            lambda progress: cancel_progress(progress, current_key=self._state._current_key, reason=reason), deep=deep
        )

    def reset(self, *, deep: bool = False) -> dict[str, Any]:
        return self._state._reset_lease(self, deep=deep)


_ACTIVE_TASK_LEASE: ContextVar[TaskLease | None] = ContextVar("active_web_task_lease", default=None)


@contextmanager
def task_lease_scope(lease: TaskLease):
    """Bind the worker's lease without changing callback signatures."""

    token = _ACTIVE_TASK_LEASE.set(lease)
    try:
        yield
    finally:
        _ACTIVE_TASK_LEASE.reset(token)


def current_task_lease() -> TaskLease | None:
    return _ACTIVE_TASK_LEASE.get()


__all__ = [
    "TaskLease",
    "TaskLeaseBinding",
    "TaskLeaseState",
    "TaskOwnershipError",
    "WorkerConnectionLost",
    "current_task_lease",
    "task_lease_scope",
]
