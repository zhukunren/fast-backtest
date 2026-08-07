"""SQLite-backed progress and mutual exclusion for Web background tasks."""
from __future__ import annotations

import copy
import os
import socket
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from uuid import uuid4

from web.progress_state import (
    cancel_progress,
    empty_progress,
    finish_progress,
    snapshot_progress,
    start_progress,
)
from web.task_store import SQLiteTaskStore


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TASK_STATE_PATH = PROJECT_ROOT / "output" / "web" / "task_state.sqlite3"
DEFAULT_LEASE_TIMEOUT_SEC = 120.0
DEFAULT_HEARTBEAT_SEC = 5.0
DEFAULT_EXCLUSIVE_GROUP = "web-exclusive-task"
_HEARTBEAT_THREAD_FACTORY = threading.Thread


class TaskOwnershipError(RuntimeError):
    """Raised when a stale worker tries to mutate a task it no longer owns."""


def resolve_task_state_path(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    raw = str(env.get("WEB_TASK_STATE_DB") or "").strip()
    path = Path(raw) if raw else DEFAULT_TASK_STATE_PATH
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def _positive_float(
    raw: object,
    *,
    name: str,
    default: float,
) -> float:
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


def task_timing_from_environment(
    environ: Mapping[str, str] | None = None,
) -> tuple[float, float]:
    env = os.environ if environ is None else environ
    lease_timeout = _positive_float(
        env.get("WEB_TASK_LEASE_TIMEOUT_SEC"),
        name="WEB_TASK_LEASE_TIMEOUT_SEC",
        default=DEFAULT_LEASE_TIMEOUT_SEC,
    )
    heartbeat = _positive_float(
        env.get("WEB_TASK_HEARTBEAT_SEC"),
        name="WEB_TASK_HEARTBEAT_SEC",
        default=DEFAULT_HEARTBEAT_SEC,
    )
    if heartbeat >= lease_timeout / 2:
        raise RuntimeError(
            "WEB_TASK_HEARTBEAT_SEC must be less than half of "
            "WEB_TASK_LEASE_TIMEOUT_SEC"
        )
    return lease_timeout, heartbeat


class SharedProgressState:
    """ProgressState-compatible facade backed by a shared SQLite task store."""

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
        self._owner_token = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex}"
        self._active_lock = threading.Lock()
        self._active_task_id = ""
        self._heartbeat_stop: threading.Event | None = None

    def empty(self) -> dict[str, Any]:
        return empty_progress(
            current_key=self._current_key,
            include_error=self._include_error,
            include_task_metadata=self._include_task_metadata,
        )

    def snapshot(self, *, deep: bool = False) -> dict[str, Any]:
        payload = self._store.read(self._state_key) or self.empty()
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

    def _set_active_task(self, task_id: str) -> None:
        with self._active_lock:
            self._active_task_id = task_id

    def _get_active_task(self) -> str:
        with self._active_lock:
            return self._active_task_id

    def _start_heartbeat(self, task_id: str) -> None:
        stop = threading.Event()
        self._heartbeat_stop = stop

        def _heartbeat() -> None:
            while not stop.wait(self._heartbeat_sec):
                payload = self._store.mutate(
                    state_key=self._state_key,
                    owner_token=self._owner_token,
                    task_id=task_id,
                    transform=lambda _progress: None,
                )
                if payload is None:
                    return

        _HEARTBEAT_THREAD_FACTORY(
            target=_heartbeat,
            name=f"web-task-heartbeat-{self._state_key}",
            daemon=True,
        ).start()

    def _stop_heartbeat(self) -> None:
        stop = self._heartbeat_stop
        self._heartbeat_stop = None
        if stop is not None:
            stop.set()

    def replace(self, progress: Mapping[str, Any]) -> None:
        expected_task_id = self._get_active_task()
        self._stop_heartbeat()
        payload = dict(progress)
        task_id = str(payload.get("task_id") or "")
        replaced = self._store.replace(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=self._owner_token,
            task_id=task_id,
            payload=payload,
            expected_owner_token=self._owner_token,
            expected_task_id=expected_task_id,
        )
        if not replaced:
            self._set_active_task("")
            raise TaskOwnershipError(
                f"task ownership lost for {self._state_key}:{expected_task_id}"
            )
        self._set_active_task(task_id if bool(payload.get("running")) else "")
        if task_id and bool(payload.get("running")):
            self._start_heartbeat(task_id)

    def start(self, *, total: int, task_id: str | None = None) -> bool:
        selected_task_id = str(task_id or "").strip() or f"task-{uuid4().hex}"
        payload = start_progress(
            total=total,
            current_key=self._current_key,
            include_error=self._include_error,
            include_task_metadata=self._include_task_metadata,
            task_id=selected_task_id,
        )
        started = self._store.try_start(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=self._owner_token,
            task_id=selected_task_id,
            payload=payload,
        )
        if not started:
            return False
        self._set_active_task(selected_task_id)
        self._start_heartbeat(selected_task_id)
        return True

    def _mutate(self, transform: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        task_id = self._get_active_task()
        if not task_id:
            raise TaskOwnershipError(f"no active task owned by {self._state_key}")
        payload = self._store.mutate(
            state_key=self._state_key,
            owner_token=self._owner_token,
            task_id=task_id,
            transform=transform,
        )
        if payload is None:
            self._stop_heartbeat()
            self._set_active_task("")
            raise TaskOwnershipError(f"task ownership lost for {self._state_key}:{task_id}")
        return payload

    def set_current(self, current: str) -> None:
        self._mutate(lambda progress: progress.__setitem__(self._current_key, current))

    def append_result(self, result: Any, *, deep: bool = False) -> None:
        item = copy.deepcopy(result) if deep else result

        def _append(progress: dict[str, Any]) -> None:
            progress.setdefault("results", []).append(item)
            progress["completed"] = int(progress.get("completed", 0) or 0) + 1

        self._mutate(_append)

    def update_metadata(self, **values: Any) -> None:
        if self._get_active_task():
            self._mutate(lambda progress: progress.update(values))
            return
        payload = self.snapshot(deep=True)
        if bool(payload.get("running")):
            raise TaskOwnershipError(
                f"cannot update metadata for task owned by another process: {self._state_key}"
            )
        payload.update(values)
        replaced = self._store.replace(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=self._owner_token,
            task_id=str(payload.get("task_id") or ""),
            payload=payload,
        )
        if not replaced:
            raise TaskOwnershipError(
                f"cannot update metadata for task owned by another process: {self._state_key}"
            )

    def finish(self, *, deep: bool = False) -> dict[str, Any]:
        payload = self._mutate(
            lambda progress: finish_progress(progress, current_key=self._current_key)
        )
        self._stop_heartbeat()
        self._set_active_task("")
        return copy.deepcopy(payload) if deep else snapshot_progress(payload)

    def cancel(self, *, reason: str = "", deep: bool = False) -> dict[str, Any]:
        payload = self._mutate(
            lambda progress: cancel_progress(
                progress,
                current_key=self._current_key,
                reason=reason,
            )
        )
        self._stop_heartbeat()
        self._set_active_task("")
        return copy.deepcopy(payload) if deep else snapshot_progress(payload)

    def reset(self, *, deep: bool = False) -> dict[str, Any]:
        expected_task_id = self._get_active_task()
        self._stop_heartbeat()
        payload = self.empty()
        replaced = self._store.replace(
            state_key=self._state_key,
            exclusive_group=self._exclusive_group,
            current_key=self._current_key,
            owner_token=self._owner_token,
            task_id="",
            payload=payload,
            expected_owner_token=self._owner_token,
            expected_task_id=expected_task_id,
        )
        self._set_active_task("")
        if not replaced:
            raise TaskOwnershipError(
                f"task ownership lost for {self._state_key}:{expected_task_id}"
            )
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
    store = SQLiteTaskStore(
        resolve_task_state_path(environ),
        lease_timeout_sec=lease_timeout,
    )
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
    "TaskOwnershipError",
    "create_web_progress_state",
    "resolve_task_state_path",
    "task_timing_from_environment",
]
