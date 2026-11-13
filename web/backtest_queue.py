"""Bounded Web run admission and worker slots in the existing task database."""

from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from web.memory_admission import MemoryAdmissionSettings, memory_admission
from web.progress_state import snapshot_progress, start_progress
from web.task_coordinator import DEFAULT_EXCLUSIVE_GROUP, SharedProgressState
from web.task_store import SQLiteTaskStore, _expire_payload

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


def available_memory_bytes() -> int | None:
    try:
        import psutil

        return max(0, int(psutil.virtual_memory().available))
    except Exception:
        return None


class WebBacktestQueue:
    """Run rows share maintenance exclusion; slots are global across WSGI processes."""

    def __init__(self, store: SQLiteTaskStore) -> None:
        self.store = store

    def _state(self, task_id: str) -> SharedProgressState:
        return SharedProgressState(
            store=self.store, state_key=RUN_PREFIX + task_id, current_key="current", include_task_metadata=True
        )

    def _active_rows(self, connection) -> list[tuple[Any, dict[str, Any]]]:
        rows = connection.execute(
            "SELECT * FROM web_task_state WHERE exclusive_group = ? ORDER BY updated_at, state_key",
            (DEFAULT_EXCLUSIVE_GROUP,),
        ).fetchall()
        active = []
        now = time.time()
        for row in rows:
            payload = self.store._row_payload(row)
            if not payload.get("running"):
                continue
            if self.store._is_stale(row, payload, now=now):
                payload = _expire_payload(payload, current_key=row["current_key"], now=now)
                payload["status"] = "failed"
                self.store._write_row(
                    connection,
                    state_key=row["state_key"],
                    exclusive_group=row["exclusive_group"],
                    current_key=row["current_key"],
                    owner_token=row["owner_token"],
                    task_id=row["task_id"],
                    payload=payload,
                    updated_at=now,
                )
            else:
                active.append((row, payload))
        return active

    def enqueue(self, names: list[str], settings: WebWorkerSettings):
        from strategies.isolation.client import IsolationExecutionError
        from web.codex_isolation_lifecycle import reconcile_pending_sandboxes

        try:
            reconcile_pending_sandboxes(self.store, RUN_PREFIX, skip_running=True)
        except IsolationExecutionError as exc:
            raise BacktestQueueError(str(exc), status_code=503) from exc
        task_id = "web-run-" + uuid4().hex
        state = self._state(task_id)
        lease = state._new_lease(task_id)
        payload = start_progress(total=len(names), current_key="current", include_task_metadata=True, task_id=task_id)
        payload.update(status="queued", names=list(names), queued_at=time.time(), cancellation_requested=False)
        connection = self.store._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            active = self._active_rows(connection)
            if any(not str(row["state_key"]).startswith(RUN_PREFIX) for row, _ in active):
                raise BacktestQueueError("maintenance_or_legacy_backtest_running")
            if len(active) >= settings.capacity:
                raise BacktestQueueError("backtest_queue_full", status_code=429)
            if sum(int(item.get("total", 0)) for _, item in active) + len(names) > settings.target_capacity:
                raise BacktestQueueError("backtest_target_capacity_exceeded", status_code=429)
            occupied = {name for _, item in active for name in item.get("names", [])}
            if occupied.intersection(names):
                raise BacktestQueueError("strategy_already_queued_or_running")
            self.store._write_row(
                connection,
                state_key=RUN_PREFIX + task_id,
                exclusive_group=DEFAULT_EXCLUSIVE_GROUP,
                current_key="current",
                owner_token=lease._owner_token,
                task_id=task_id,
                payload=payload,
                updated_at=time.time(),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        try:
            state._start_heartbeat(lease)
        except Exception:
            lease.cancel(reason="heartbeat_start_failed")
            raise
        return lease

    def get(self, task_id: str) -> dict[str, Any] | None:
        payload = self.store.read(RUN_PREFIX + task_id)
        if payload is None:
            return None
        if not payload.get("running"):
            payload["status"] = (
                "cancelled" if payload.get("cancelled") else "failed" if payload.get("failed") else "completed"
            )
        return snapshot_progress(payload)

    def latest(self, *, active_only: bool = False) -> dict[str, Any] | None:
        connection = self.store._connect()
        try:
            rows = connection.execute(
                "SELECT task_id FROM web_task_state WHERE state_key LIKE ? ORDER BY updated_at DESC, state_key",
                (RUN_PREFIX + "%",),
            ).fetchall()
        finally:
            connection.close()
        for row in rows:
            payload = self.get(row["task_id"])
            if payload and (not active_only or payload.get("running")):
                return payload
        return None

    def request_cancel(self, task_id: str) -> dict[str, Any] | None:
        connection = self.store._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM web_task_state WHERE state_key = ?", (RUN_PREFIX + task_id,)
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            payload = self.store._row_payload(row)
            if payload.get("running"):
                now = time.time()
                if self.store._is_stale(row, payload, now=now):
                    payload = _expire_payload(payload, current_key=row["current_key"], now=now)
                    payload["status"] = "failed"
                else:
                    payload["cancellation_requested"] = True
                    payload["status"] = "cancelling"
                self.store._write_row(
                    connection,
                    state_key=row["state_key"],
                    exclusive_group=row["exclusive_group"],
                    current_key=row["current_key"],
                    owner_token=row["owner_token"],
                    task_id=task_id,
                    payload=payload,
                    updated_at=time.time(),
                )
            connection.commit()
            return self.get(task_id)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def claim_slot(
        self, lease, settings: WebWorkerSettings, available_bytes: int | None, *, available_commit: int | None = None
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
        connection = self.store._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS web_backtest_slots (slot TEXT PRIMARY KEY, task_id TEXT NOT NULL, owner_token TEXT NOT NULL)"
            )
            active = self._active_rows(connection)
            owners = {(row["task_id"], row["owner_token"]) for row, _ in active}
            live = self._live_slots(connection, owners)
            physical, commit = settings.required_memory(len(live), commit_aware=available_commit is not None)
            if available_bytes < physical or (
                available_commit is not None and commit is not None and available_commit < commit
            ):
                connection.commit()
                return None
            worker_limit = 1 if admission.serial_only else settings.workers
            if (lease.task_id, lease._owner_token) not in owners or len(live) >= worker_limit:
                connection.commit()
                return None
            current = next(item for row, item in active if row["task_id"] == lease.task_id)
            if current.get("cancellation_requested"):
                connection.commit()
                return None
            # Give an earlier waiting request its first slot before this run
            # takes a second slot, while allowing all slots for a lone batch.
            holding = {slot["task_id"] for slot in live}
            waiting = sorted(
                [
                    (float(item.get("queued_at", 0)), row["task_id"])
                    for row, item in active
                    if row["state_key"].startswith(RUN_PREFIX)
                    and not item.get("cancellation_requested")
                    and row["task_id"] not in holding
                ]
            )
            if waiting and waiting[0][1] != lease.task_id:
                connection.commit()
                return None
            slot = uuid4().hex
            connection.execute(
                "INSERT INTO web_backtest_slots VALUES (?, ?, ?)", (slot, lease.task_id, lease._owner_token)
            )
            connection.commit()
            return slot
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def release_slot(self, slot: str) -> None:
        connection = self.store._connect()
        try:
            connection.execute("DELETE FROM web_backtest_slots WHERE slot = ?", (slot,))
        finally:
            connection.close()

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
        connection = self.store._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            table = connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'web_backtest_slots'").fetchone()
            owners = {(row["task_id"], row["owner_token"]) for row, _ in self._active_rows(connection)}
            count = len(self._live_slots(connection, owners)) if table else 0
            connection.commit()
            return count
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
