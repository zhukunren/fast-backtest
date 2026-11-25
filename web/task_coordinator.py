"""SQLite-backed progress and mutual exclusion for Web background tasks."""

from __future__ import annotations

import copy
import os
import socket
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from sqlite3 import Connection
from typing import Any
from uuid import uuid4

from web.progress_state import empty_progress, snapshot_progress, start_progress
from web.task_lease import TaskLease, TaskLeaseBinding, TaskOwnershipError, WorkerConnectionLost
from web.task_store import SQLiteTaskStore, TaskRecord

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = Path(__file__).resolve().parent
# Keep the default coordination database inside the Web subsystem.  The
# repository-level ``output`` directory may be read-only in packaged or
# sandboxed launches, while task coordination must be writable before any
# backtest request can be accepted.  Deployments that share state across
# workers can still set WEB_TASK_STATE_DB explicitly.
DEFAULT_TASK_STATE_PATH = WEB_ROOT / "data" / "task_state.sqlite3"
DEFAULT_LEASE_TIMEOUT_SEC = 120.0
DEFAULT_HEARTBEAT_SEC = 5.0
DEFAULT_EXCLUSIVE_GROUP = "web-exclusive-task"
_HEARTBEAT_THREAD_FACTORY = threading.Thread


def resolve_task_state_path(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    raw = str(env.get("WEB_TASK_STATE_DB") or "").strip()
    path = Path(raw) if raw else DEFAULT_TASK_STATE_PATH
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def _positive_float(raw: object, *, name: str, default: float) -> float:
    text = str(raw or "").strip()
    if not text:
        return float(default)
    try:
        value = float(text)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"{name} must be a positive number") from exc
    if value <= 0:
        raise RuntimeError(f"{name} must be a positive number")
    return value


def task_timing_from_environment(environ: Mapping[str, str] | None = None) -> tuple[float, float]:
    env = os.environ if environ is None else environ
    lease_timeout = _positive_float(
        env.get("WEB_TASK_LEASE_TIMEOUT_SEC"), name="WEB_TASK_LEASE_TIMEOUT_SEC", default=DEFAULT_LEASE_TIMEOUT_SEC
    )
    heartbeat = _positive_float(
        env.get("WEB_TASK_HEARTBEAT_SEC"), name="WEB_TASK_HEARTBEAT_SEC", default=DEFAULT_HEARTBEAT_SEC
    )
    if heartbeat >= lease_timeout / 2:
        raise RuntimeError("WEB_TASK_HEARTBEAT_SEC must be less than half of WEB_TASK_LEASE_TIMEOUT_SEC")
    return lease_timeout, heartbeat


class SharedProgressState:
    """Shared Web progress state backed by a SQLite task store."""

    def __init__(
        self,
        *,
        store: SQLiteTaskStore,
        state_key: str,
        current_key: str,
        exclusive_group: str = DEFAULT_EXCLUSIVE_GROUP,
        include_error: bool = False,
        include_task_metadata: bool = True,
        heartbeat_sec: float = DEFAULT_HEARTBEAT_SEC,
    ) -> None:
        self._store = store
        self._state_key = str(state_key)
        self._current_key = str(current_key)
        self._exclusive_group = str(exclusive_group)
        self._include_error = bool(include_error)
        self._include_task_metadata = bool(include_task_metadata)
        self._heartbeat_sec = float(heartbeat_sec)
        self._owner_prefix = f"{socket.gethostname()}:{os.getpid()}"
        self._thread_leases = threading.local()

    @property
    def task_store(self) -> SQLiteTaskStore:
        return self._store

    def export_worker_binding(self, lease: TaskLease) -> TaskLeaseBinding:
        if lease._state is not self:
            raise TaskOwnershipError("cannot export a lease owned by another state")
        lease.checkpoint()
        return TaskLeaseBinding(
            state_db=self._store.path,
            state_key=self._state_key,
            current_key=self._current_key,
            lease_timeout_sec=self._store.lease_timeout_sec,
            task_id=lease.task_id,
            owner_token=lease._owner_token,
        )

    @classmethod
    def attach_worker(cls, binding: TaskLeaseBinding) -> TaskLease:
        state = cls(
            store=SQLiteTaskStore(binding.state_db, lease_timeout_sec=binding.lease_timeout_sec),
            state_key=binding.state_key,
            current_key=binding.current_key,
        )
        return state.attach_task_lease(task_id=binding.task_id, owner_token=binding.owner_token)

    def empty(self) -> dict[str, Any]:
        return empty_progress(
            current_key=self._current_key,
            include_error=self._include_error,
            include_task_metadata=self._include_task_metadata,
        )

    def read(self) -> dict[str, Any] | None:
        """Read the stored task without adding progress snapshot fields."""
        return self._store.read(self._state_key)

    def request_cancel(
        self, *, task_id: str, authorize: Callable[[dict[str, Any]], None] | None, status: str | None = None
    ) -> bool:
        return self._store.request_cancel(
            state_key=self._state_key, task_id=task_id, authorize=authorize, status=status
        )

    def update_task(self, *, task_id: str, transform: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        return self._store.update_task(state_key=self._state_key, task_id=task_id, transform=transform)

    def snapshot(self, *, deep: bool = False) -> dict[str, Any]:
        payload = self.read() or self.empty()
        if deep:
            out = copy.deepcopy(payload)
            return snapshot_progress(out)
        return snapshot_progress(payload)

    def is_running(self) -> bool:
        return bool(self.snapshot().get("running"))

    def is_stale(self, *, stale_after_sec: float) -> bool:
        progress = self.snapshot()
        if not bool(progress.get("running")):
            return False
        updated = float(progress.get("updated_at", 0.0) or progress.get("start_time", 0.0) or 0.0)
        return updated > 0 and time.time() - updated > float(stale_after_sec)

    def _new_lease(self, task_id: str) -> TaskLease:
        return TaskLease(
            self,
            task_id=str(task_id),
            _owner_token=f"{self._owner_prefix}:{uuid4().hex}",
            _heartbeat_stop=threading.Event(),
        )

    def attach_task_lease(self, *, task_id: str, owner_token: str) -> TaskLease:
        """Attach a worker process to an already-owned task.

        The parent remains responsible for the heartbeat and task completion;
        the attached lease only permits publication while the same SQLite
        owner is still active.  This is the process boundary used by the Web
        batch executor and avoids copying a live lease object into a child.
        """
        lease = TaskLease(self, task_id=str(task_id), _owner_token=str(owner_token), _heartbeat_stop=threading.Event())
        if not self._renew_lease(lease):
            raise TaskOwnershipError(f"cannot attach to task lease {self._state_key}:{task_id}")
        return lease

    def _bind_thread_lease(self, lease: TaskLease) -> None:
        self._thread_leases.lease = lease

    def _thread_lease(self) -> TaskLease | None:
        lease = getattr(self._thread_leases, "lease", None)
        return lease if isinstance(lease, TaskLease) and lease._state is self else None

    def _require_thread_lease(self) -> TaskLease:
        lease = self._thread_lease()
        if lease is None:
            raise TaskOwnershipError(f"no task lease is bound for {self._state_key}; use start_task() in workers")
        return lease

    def _clear_thread_lease(self, lease: TaskLease) -> None:
        if self._thread_lease() is lease:
            self._thread_leases.lease = None

    def _start_heartbeat(self, lease: TaskLease) -> None:
        stop = lease._heartbeat_stop

        # A newly claimed lease must be live before its background thread gets
        # its first time slice. Otherwise a very short test/deployment lease
        # can expire while a loaded interpreter delays the first wait cycle.
        if not self._renew_lease(lease):
            self._stop_heartbeat(lease)
            return

        def _heartbeat() -> None:
            while not stop.wait(self._heartbeat_sec):
                if not self._renew_lease(lease):
                    self._stop_heartbeat(lease)
                    return

        _HEARTBEAT_THREAD_FACTORY(target=_heartbeat, name=f"web-task-heartbeat-{self._state_key}", daemon=True).start()

    def _renew_lease(self, lease: TaskLease) -> bool:
        return (
            self._store.mutate(
                state_key=self._state_key,
                owner_token=lease._owner_token,
                task_id=lease.task_id,
                transform=lambda _progress: None,
            )
            is not None
        )

    @staticmethod
    def _stop_heartbeat(lease: TaskLease) -> None:
        lease._heartbeat_stop.set()

    def _ownership_lost(self, lease: TaskLease) -> TaskOwnershipError:
        self._stop_heartbeat(lease)
        self._clear_thread_lease(lease)
        return TaskOwnershipError(f"task ownership lost for {self._state_key}:{lease.task_id}")

    def _read_owned_lease(self, lease: TaskLease, connection: Connection) -> dict[str, Any]:
        payload = self._store.read_owned(
            connection, state_key=self._state_key, task_id=lease.task_id, owner_token=lease._owner_token
        )
        if payload is None:
            raise self._ownership_lost(lease)
        return payload

    def _mutate_lease(self, lease: TaskLease, transform: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        payload = self._store.mutate(
            state_key=self._state_key, owner_token=lease._owner_token, task_id=lease.task_id, transform=transform
        )
        if payload is None:
            raise self._ownership_lost(lease)
        return payload

    def _checkpoint_lease(self, lease: TaskLease) -> dict[str, Any]:
        def check(progress):
            if progress.get("worker_connection_lost"):
                raise WorkerConnectionLost("worker control connection lost")

        return self._mutate_lease(lease, check)

    def _replace_lease(self, lease: TaskLease, progress: Mapping[str, Any]) -> None:
        payload = dict(progress)
        payload_task_id = str(payload.get("task_id") or "")
        if payload_task_id and payload_task_id != lease.task_id:
            raise ValueError("task lease cannot replace progress for another task")
        if self._include_task_metadata:
            payload["task_id"] = lease.task_id
        replaced = self._store.replace(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=lease._owner_token,
            task_id=lease.task_id,
            payload=payload,
            expected_owner_token=lease._owner_token,
            expected_task_id=lease.task_id,
        )
        if not replaced:
            raise self._ownership_lost(lease)
        if not bool(payload.get("running")):
            self._stop_heartbeat(lease)
            self._clear_thread_lease(lease)

    def _reset_lease(self, lease: TaskLease, *, deep: bool) -> dict[str, Any]:
        payload = self.empty()
        replaced = self._store.replace(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=lease._owner_token,
            task_id="",
            payload=payload,
            expected_owner_token=lease._owner_token,
            expected_task_id=lease.task_id,
        )
        if not replaced:
            raise self._ownership_lost(lease)
        self._stop_heartbeat(lease)
        self._clear_thread_lease(lease)
        return copy.deepcopy(payload) if deep else snapshot_progress(payload)

    def replace(self, progress: Mapping[str, Any]) -> None:
        lease = self._thread_lease()
        if lease is not None:
            lease.replace(progress)
            return

        payload = dict(progress)
        task_id = str(payload.get("task_id") or "")
        if bool(payload.get("running")):
            task_id = task_id or f"task-{uuid4().hex}"
            if self._include_task_metadata:
                payload["task_id"] = task_id
        owner_token = f"{self._owner_prefix}:replace:{uuid4().hex}"
        replaced = self._store.replace(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=owner_token,
            task_id=task_id,
            payload=payload,
        )
        if not replaced:
            raise TaskOwnershipError(f"cannot replace progress owned by another task: {self._state_key}")
        if bool(payload.get("running")):
            replacement_lease = TaskLease(
                self, task_id=task_id, _owner_token=owner_token, _heartbeat_stop=threading.Event()
            )
            self._bind_thread_lease(replacement_lease)
            self._start_heartbeat(replacement_lease)

    def start_task(
        self,
        *,
        total: int,
        task_id: str | None = None,
        initial_metadata: Mapping[str, Any] | None = None,
        admit: Callable[[list[TaskRecord]], None] | None = None,
    ) -> TaskLease | None:
        selected_task_id = str(task_id or "").strip() or f"task-{uuid4().hex}"
        payload = start_progress(
            total=total,
            current_key=self._current_key,
            include_error=self._include_error,
            include_task_metadata=self._include_task_metadata,
            task_id=selected_task_id,
        )
        if initial_metadata:
            payload.update(initial_metadata)
        lease = self._new_lease(selected_task_id)
        started = self._store.try_start(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=lease._owner_token,
            task_id=selected_task_id,
            payload=payload,
            admit=admit,
        )
        if not started:
            return None
        try:
            self._start_heartbeat(lease)
        except Exception:
            try:
                lease.cancel(reason="heartbeat_start_failed")
            except TaskOwnershipError:
                pass
            raise
        return lease

    def set_current(self, current: str) -> None:
        self._require_thread_lease().set_current(current)

    def append_result(self, result: Any, *, deep: bool = False) -> None:
        self._require_thread_lease().append_result(result, deep=deep)

    def update_metadata(self, **values: Any) -> None:
        lease = self._thread_lease()
        if lease is not None:
            lease.update_metadata(**values)
            return
        payload = self.snapshot(deep=True)
        if bool(payload.get("running")):
            raise TaskOwnershipError(f"cannot update metadata for task owned by another process: {self._state_key}")
        payload.update(values)
        replaced = self._store.replace(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=f"{self._owner_prefix}:metadata:{uuid4().hex}",
            task_id=str(payload.get("task_id") or ""),
            payload=payload,
        )
        if not replaced:
            raise TaskOwnershipError(f"cannot update metadata for task owned by another process: {self._state_key}")

    def finish(self, *, deep: bool = False) -> dict[str, Any]:
        return self._require_thread_lease().finish(deep=deep)

    def cancel(self, *, reason: str = "", deep: bool = False) -> dict[str, Any]:
        return self._require_thread_lease().cancel(reason=reason, deep=deep)

    def reset(self, *, deep: bool = False) -> dict[str, Any]:
        lease = self._thread_lease()
        if lease is not None:
            return lease.reset(deep=deep)
        payload = self.empty()
        replaced = self._store.replace(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=f"{self._owner_prefix}:reset:{uuid4().hex}",
            task_id="",
            payload=payload,
        )
        if not replaced:
            raise TaskOwnershipError(f"cannot reset progress owned by another task: {self._state_key}")
        return copy.deepcopy(payload) if deep else snapshot_progress(payload)


def create_web_progress_state(
    *,
    state_key: str,
    current_key: str,
    include_error: bool = False,
    include_task_metadata: bool = True,
    exclusive_group: str = DEFAULT_EXCLUSIVE_GROUP,
    environ: Mapping[str, str] | None = None,
) -> SharedProgressState:
    lease_timeout, heartbeat = task_timing_from_environment(environ)
    store = SQLiteTaskStore(resolve_task_state_path(environ), lease_timeout_sec=lease_timeout)
    return SharedProgressState(
        store=store,
        state_key=state_key,
        current_key=current_key,
        exclusive_group=exclusive_group,
        include_error=include_error,
        include_task_metadata=include_task_metadata,
        heartbeat_sec=heartbeat,
    )


__all__ = [
    "DEFAULT_EXCLUSIVE_GROUP",
    "DEFAULT_HEARTBEAT_SEC",
    "DEFAULT_LEASE_TIMEOUT_SEC",
    "DEFAULT_TASK_STATE_PATH",
    "SQLiteTaskStore",
    "SharedProgressState",
    "TaskLease",
    "TaskOwnershipError",
    "create_web_progress_state",
    "resolve_task_state_path",
    "task_timing_from_environment",
]
