"""SQLite-backed progress and mutual exclusion for Web background tasks."""

from __future__ import annotations

import copy
import logging
import os
import socket
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from sqlite3 import Connection, OperationalError
from typing import Any
from uuid import uuid4

from web.tasks.lease import TaskLease, TaskLeaseBinding, TaskOwnershipError, WorkerConnectionLost
from web.tasks.projection import cancel_progress, empty_progress, finish_progress, snapshot_progress, start_progress
from web.tasks.store import SQLiteTaskStore, TaskRecord

PROJECT_ROOT = Path(__file__).resolve().parents[1].parent
WEB_ROOT = Path(__file__).resolve().parents[1]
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
        heartbeat_sec: float = DEFAULT_HEARTBEAT_SEC,
    ) -> None:
        self._store = store
        self._state_key = str(state_key)
        self._current_key = str(current_key)
        self._exclusive_group = str(exclusive_group)
        self._include_error = bool(include_error)
        self._heartbeat_sec = float(heartbeat_sec)
        self._owner_prefix = f"{socket.gethostname()}:{os.getpid()}"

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
        return empty_progress(current_key=self._current_key, include_error=self._include_error)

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
        payload = self._store.update_task(state_key=self._state_key, task_id=task_id, transform=transform)
        if payload is None:
            raise TaskOwnershipError(f"task record was replaced or removed for {self._state_key}:{task_id}")
        return payload

    def update_terminal_metadata(self, *, task_id: str, **values: Any) -> None:
        """Attach post-run metadata to the selected completed task."""

        def update(payload: dict[str, Any]) -> None:
            if payload.get("running"):
                raise TaskOwnershipError(
                    f"cannot update terminal metadata for running task {self._state_key}:{task_id}"
                )
            payload.update(values)

        self.update_task(task_id=task_id, transform=update)

    def snapshot(self, *, deep: bool = False) -> dict[str, Any]:
        payload = self.read() or self.empty()
        if deep:
            out = copy.deepcopy(payload)
            return snapshot_progress(out)
        return snapshot_progress(payload)

    def is_running(self) -> bool:
        return bool(self.snapshot().get("running"))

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

    def _start_heartbeat(self, lease: TaskLease) -> None:
        stop = lease._heartbeat_stop

        # A newly claimed lease must be live before its background thread gets
        # its first time slice. Otherwise a very short test/deployment lease
        # can expire while a loaded interpreter delays the first wait cycle.
        if not self._renew_lease(lease):
            lease.stop_heartbeat()
            return

        def _heartbeat() -> None:
            while not stop.wait(self._heartbeat_sec):
                try:
                    alive = self._renew_lease(lease)
                except OperationalError as exc:
                    if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                        continue
                    logging.getLogger(__name__).exception("Web task heartbeat failed")
                    alive = False
                if not alive:
                    lease.stop_heartbeat()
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

    def _ownership_lost(self, lease: TaskLease) -> TaskOwnershipError:
        lease.stop_heartbeat()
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
            total=total, current_key=self._current_key, include_error=self._include_error, task_id=selected_task_id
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


def create_web_progress_state(
    *,
    state_key: str,
    current_key: str,
    include_error: bool = False,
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
        heartbeat_sec=heartbeat,
    )


__all__ = [
    "cancel_progress",
    "empty_progress",
    "finish_progress",
    "snapshot_progress",
    "start_progress",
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
