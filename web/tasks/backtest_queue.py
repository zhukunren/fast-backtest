"""Bounded Web run admission and worker slots in the existing task database."""

from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from web.tasks.lease import TaskLease, TaskOwnershipError
from web.tasks.memory_admission import MemoryAdmissionSettings, memory_admission
from web.tasks.progress import DEFAULT_EXCLUSIVE_GROUP, SharedProgressState
from web.tasks.projection import cancel_progress, finish_progress, snapshot_progress
from web.tasks.store import SQLiteTaskStore, TaskRecord
from web.tasks.worker_memory import available_memory_bytes as available_memory_bytes

RUN_PREFIX = "backtest-run:"


class BacktestQueueError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.status_code = status_code


def _positive_setting(name: str, default: float) -> float:
    value = float(os.environ.get(name, str(default)))
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return value


def _integer_setting(name: str, default: int) -> int:
    value = _positive_setting(name, default)
    if not value.is_integer():
        raise ValueError(f"{name} must be a positive integer")
    return int(value)


def _terminal_status(progress: dict[str, Any]) -> str:
    return "cancelled" if progress.get("cancelled") else "failed" if progress.get("failed") else "completed"


@dataclass(frozen=True)
class WebWorkerSettings:
    workers: int = 2
    capacity: int = 8
    target_capacity: int = 128
    memory_bytes: int = 2 * 1024**3
    parent_reserve_bytes: int = 1024**3
    timeout_sec: float = 1800.0
    resource_wait_sec: float = 120.0
    kernel_threads: int = 1
    max_jobs_per_worker: int = 32

    @classmethod
    def from_environment(cls) -> "WebWorkerSettings":
        return cls._from_environment(default_workers=2, default_memory_mb=2048)

    @classmethod
    def for_library(cls) -> "WebWorkerSettings":
        # Real three-year library runs exceed 2 GiB even in a fresh process.
        # The heaviest current library profile needs over 4 GiB private commit.
        # One 6 GiB worker leaves headroom without concurrent allocation peaks.
        return cls._from_environment(default_workers=1, default_memory_mb=6144)

    @classmethod
    def _from_environment(cls, *, default_workers: int, default_memory_mb: int) -> "WebWorkerSettings":
        workers = min(os.cpu_count() or 1, _integer_setting("WEB_BACKTEST_WORKERS", default_workers))
        uses_swap = MemoryAdmissionSettings.from_environment().swap_budget_bytes > 0
        if uses_swap:
            workers = 1
        threads = _integer_setting("WEB_BACKTEST_KERNEL_THREADS", 1)
        return cls(
            workers=max(1, workers),
            capacity=_integer_setting("WEB_BACKTEST_QUEUE_CAPACITY", 8),
            target_capacity=_integer_setting("WEB_BACKTEST_TARGET_CAPACITY", 128),
            memory_bytes=max(512, _integer_setting("WEB_BACKTEST_WORKER_RESERVE_MB", default_memory_mb)) * 1024**2,
            parent_reserve_bytes=max(512, _integer_setting("WEB_BACKTEST_PARENT_RESERVE_MB", 1024)) * 1024**2,
            timeout_sec=_positive_setting("WEB_BACKTEST_TIMEOUT_SEC", 1800),
            resource_wait_sec=_positive_setting("WEB_BACKTEST_RESOURCE_WAIT_SEC", 120),
            kernel_threads=min(os.cpu_count() or 1, max(1, threads)) if workers == 1 else 1,
            max_jobs_per_worker=_integer_setting("WEB_BACKTEST_MAX_JOBS_PER_WORKER", 1 if uses_swap else 32),
        )

    def required_memory(self, occupied_slots: int, *, commit_aware: bool) -> tuple[int, int | None]:
        count = occupied_slots + 1
        physical_worker = min(self.memory_bytes, 1024**3) if commit_aware else self.memory_bytes
        physical = count * physical_worker + self.parent_reserve_bytes
        commit = count * self.memory_bytes + self.parent_reserve_bytes if commit_aware else None
        return physical, commit


class WebBacktestQueue:
    """Run rows share maintenance exclusion; slots are global across WSGI processes."""

    def __init__(self, store: SQLiteTaskStore) -> None:
        self.store = store

    def _state(self, task_id: str) -> SharedProgressState:
        return SharedProgressState(store=self.store, state_key=RUN_PREFIX + task_id, current_key="current")

    def enqueue(self, names: list[str], settings: WebWorkerSettings) -> TaskLease:
        from strategies.isolation.client import IsolationExecutionError
        from web.domains.codex.execution.isolation_lifecycle import reconcile_web_sandboxes

        try:
            reconcile_web_sandboxes(self.store)
        except IsolationExecutionError as exc:
            raise BacktestQueueError(str(exc), status_code=503) from exc

        def admit(active: list[TaskRecord]) -> None:
            if any(not record.payload.get("running") for record in active):
                raise BacktestQueueError("sandbox_cleanup_pending", status_code=503)
            if any(not record.state_key.startswith(RUN_PREFIX) for record in active):
                raise BacktestQueueError("maintenance_or_legacy_backtest_running")
            if len(active) >= settings.capacity:
                raise BacktestQueueError("backtest_queue_full", status_code=429)
            if sum(int(record.payload.get("total", 0)) for record in active) + len(names) > settings.target_capacity:
                raise BacktestQueueError("backtest_target_capacity_exceeded", status_code=429)
            occupied = {name for record in active for name in record.payload.get("names", [])}
            if occupied.intersection(names):
                raise BacktestQueueError("strategy_already_queued_or_running")

        task_id = "web-run-" + uuid4().hex
        lease = self._state(task_id).start_task(
            total=len(names),
            task_id=task_id,
            initial_metadata={
                "status": "queued",
                "names": list(names),
                "queued_at": time.time(),
                "cancellation_requested": False,
            },
            admit=admit,
        )
        if lease is None:
            raise BacktestQueueError("repository_restart_pending")
        return lease

    def get(self, task_id: str) -> dict[str, Any] | None:
        payload = self.store.read(RUN_PREFIX + task_id)
        if payload is None:
            return None
        if not payload.get("running"):
            status = payload.get("status")
            if status not in ("completed", "failed", "cancelled"):
                status = _terminal_status(payload)
            payload.update(status=status, failed=status == "failed", cancelled=status == "cancelled", active_workers=0)
        return snapshot_progress(payload)

    def latest_active(self) -> dict[str, Any] | None:
        payload = self.store.latest_running_payload(state_key_prefix=RUN_PREFIX)
        return snapshot_progress(payload) if payload is not None else None

    def request_cancel(self, task_id: str) -> dict[str, Any] | None:
        if not self.store.request_cancel(
            state_key=RUN_PREFIX + task_id,
            task_id=task_id,
            authorize=None,
            status="cancelling",
            expire_before_request=True,
        ):
            return None
        return self.get(task_id)

    def finish(self, lease: TaskLease, *, cancel_reason: str = "") -> None:
        """Commit the queue terminal state after its processes have been reaped."""

        def finish(progress: dict[str, Any]) -> None:
            if cancel_reason or progress.get("cancellation_requested"):
                cancel_progress(progress, current_key="current", reason=cancel_reason or "user_cancelled")
            else:
                finish_progress(progress, current_key="current")
            progress.update(status=_terminal_status(progress), active_workers=0)

        try:
            lease.finalize(finish)
        except TaskOwnershipError:
            pass
        finally:
            lease.stop_heartbeat()

    def claim_slot(
        self,
        lease: TaskLease,
        settings: WebWorkerSettings,
        available_bytes: int | None,
        *,
        available_commit: int | None = None,
    ) -> str | None:
        # With measured commit headroom, reserve the full private allocation
        # budget plus physical startup memory. Windows may page cold memory.
        # Unknown commit retains the full physical-memory admission rule.
        admission = memory_admission(available_bytes)
        available_bytes = admission.budget_bytes
        physical, commit = settings.required_memory(0, commit_aware=available_commit is not None)
        if available_bytes is None or available_bytes < physical:
            return None
        if available_commit is not None and commit is not None and available_commit < commit:
            return None
        with self.store.connection(write=True) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS web_backtest_slots (slot TEXT PRIMARY KEY, task_id TEXT NOT NULL, owner_token TEXT NOT NULL)"
            )
            active = self.store.running_records(connection, exclusive_group=DEFAULT_EXCLUSIVE_GROUP)
            owners = {(record.task_id, record.owner_token) for record in active}
            live = self._live_slots(connection, owners)
            physical, commit = settings.required_memory(len(live), commit_aware=available_commit is not None)
            if available_bytes < physical or (
                available_commit is not None and commit is not None and available_commit < commit
            ):
                return None
            worker_limit = 1 if admission.serial_only else settings.workers
            current = next(
                (record for record in active if lease.matches_owner(record.task_id, record.owner_token)), None
            )
            if current is None or len(live) >= worker_limit:
                return None
            if current.payload.get("cancellation_requested"):
                return None
            # Give an earlier waiting request its first slot before this run
            # takes a second slot, while allowing all slots for a lone batch.
            holding = {slot["task_id"] for slot in live}
            waiting = sorted(
                [
                    (float(record.payload.get("queued_at", 0)), record.task_id)
                    for record in active
                    if record.state_key.startswith(RUN_PREFIX)
                    and not record.payload.get("cancellation_requested")
                    and record.task_id not in holding
                ]
            )
            if waiting and waiting[0][1] != current.task_id:
                return None
            slot = uuid4().hex
            connection.execute(
                "INSERT INTO web_backtest_slots VALUES (?, ?, ?)", (slot, current.task_id, current.owner_token)
            )
            return slot

    def release_slot(self, slot: str) -> None:
        with self.store.connection(write=True) as connection:
            connection.execute("DELETE FROM web_backtest_slots WHERE slot = ?", (slot,))

    @staticmethod
    def _live_slots(connection, owners) -> list:
        slots = connection.execute("SELECT * FROM web_backtest_slots").fetchall()
        live = []
        for slot in slots:
            if (slot["task_id"], slot["owner_token"]) in owners:
                live.append(slot)
            else:
                connection.execute("DELETE FROM web_backtest_slots WHERE slot = ?", (slot["slot"],))
        return live

    def slot_count(self) -> int:
        with self.store.connection(write=True) as connection:
            table = connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'web_backtest_slots'").fetchone()
            active = self.store.running_records(connection, exclusive_group=DEFAULT_EXCLUSIVE_GROUP)
            owners = {(record.task_id, record.owner_token) for record in active}
            count = len(self._live_slots(connection, owners)) if table else 0
            return count
