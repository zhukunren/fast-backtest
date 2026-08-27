"""Typed SQLite research tasks with one explicit heavy-resource lease."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Literal
from uuid import uuid4


ResearchTaskKind = Literal["strategy_backtest", "factor_evaluation"]
ResearchTaskStatus = Literal[
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    "timed_out",
]
_KINDS = frozenset({"strategy_backtest", "factor_evaluation"})
_ACTIVE_STATUSES = ("pending", "running")
_TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled", "timed_out"})


class ResourceBusyError(RuntimeError):
    """The requested heavy resource already has an active task."""


class TaskNotFoundError(LookupError):
    """No task exists for the requested id."""


class TaskOwnershipError(RuntimeError):
    """A worker attempted to mutate a task it does not own."""


def _now() -> float:
    return time.time()


def _normalize_names(values: Iterable[object]) -> tuple[str, ...]:
    names = tuple(sorted({str(value).strip() for value in values if str(value).strip()}, key=str.casefold))
    if not names:
        raise ValueError("target_names cannot be empty")
    return names


@dataclass(frozen=True, slots=True)
class ResearchTask:
    task_id: str
    kind: ResearchTaskKind
    target_names: tuple[str, ...]
    run_contract_hash: str
    resource: str
    status: ResearchTaskStatus
    stage: str
    progress: float
    error: str
    submitted_at: float
    started_at: float | None
    finished_at: float | None
    owner: str
    lease_expires_at: float | None
    cancellation_requested: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "kind": self.kind,
            "target_names": list(self.target_names),
            "run_contract_hash": self.run_contract_hash,
            "resource": self.resource,
            "status": self.status,
            "stage": self.stage,
            "progress": self.progress,
            "error": self.error,
            "submitted_at": self.submitted_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "owner": self.owner,
            "lease_expires_at": self.lease_expires_at,
            "cancellation_requested": self.cancellation_requested,
        }

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "ResearchTask":
        return cls(
            task_id=str(payload["task_id"]),
            kind=str(payload["kind"]),  # type: ignore[arg-type]
            target_names=tuple(str(item) for item in payload["target_names"]),
            run_contract_hash=str(payload.get("run_contract_hash") or ""),
            resource=str(payload["resource"]),
            status=str(payload["status"]),  # type: ignore[arg-type]
            stage=str(payload.get("stage") or ""),
            progress=float(payload.get("progress", 0.0)),
            error=str(payload.get("error") or ""),
            submitted_at=float(payload["submitted_at"]),
            started_at=None if payload.get("started_at") is None else float(payload["started_at"]),
            finished_at=None if payload.get("finished_at") is None else float(payload["finished_at"]),
            owner=str(payload.get("owner") or ""),
            lease_expires_at=(
                None if payload.get("lease_expires_at") is None else float(payload["lease_expires_at"])
            ),
            cancellation_requested=bool(payload.get("cancellation_requested", False)),
        )


class ResearchTaskCoordinator:
    """Cross-process task identity and resource exclusion."""

    def __init__(self, path: str | Path, *, lease_timeout_sec: float = 120.0) -> None:
        timeout = float(lease_timeout_sec)
        if timeout <= 0:
            raise ValueError("lease_timeout_sec must be positive")
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lease_timeout_sec = timeout
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=30000")
        return connection

    def _initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS research_tasks (
                    task_id TEXT PRIMARY KEY,
                    resource TEXT NOT NULL,
                    status TEXT NOT NULL,
                    owner_token TEXT NOT NULL,
                    lease_expires_at REAL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS research_tasks_resource_status "
                "ON research_tasks(resource, status)"
            )
        finally:
            connection.close()

    @staticmethod
    def _encode(payload: Mapping[str, Any]) -> str:
        return json.dumps(dict(payload), ensure_ascii=True, sort_keys=True, separators=(",", ":"))

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        payload = json.loads(str(row["payload_json"]))
        if not isinstance(payload, dict):
            raise RuntimeError("research task payload is not an object")
        return payload

    def _expire_locked(self, connection: sqlite3.Connection, *, now: float) -> None:
        rows = connection.execute(
            "SELECT * FROM research_tasks WHERE status IN ('pending', 'running') "
            "AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?",
            (now,),
        ).fetchall()
        for row in rows:
            payload = self._decode(row)
            payload.update(
                {
                    "status": "timed_out",
                    "stage": "timed_out",
                    "error": "resource lease expired",
                    "finished_at": now,
                    "lease_expires_at": None,
                    "owner": "",
                }
            )
            connection.execute(
                "UPDATE research_tasks SET status = ?, owner_token = '', lease_expires_at = NULL, "
                "payload_json = ? WHERE task_id = ?",
                ("timed_out", self._encode(payload), str(row["task_id"])),
            )

    def submit(
        self,
        *,
        kind: ResearchTaskKind,
        target_names: Iterable[object],
        run_contract_hash: str,
        resource: str = "panel_cpu_memory",
        task_id: str | None = None,
    ) -> ResearchTask:
        selected_kind = str(kind)
        if selected_kind not in _KINDS:
            raise ValueError(f"unsupported research task kind: {kind}")
        selected_resource = str(resource).strip()
        if not selected_resource:
            raise ValueError("resource is required")
        selected_id = str(task_id or f"task-{uuid4().hex}").strip()
        names = _normalize_names(target_names)
        submitted = _now()
        payload = {
            "task_id": selected_id,
            "kind": selected_kind,
            "target_names": list(names),
            "run_contract_hash": str(run_contract_hash or ""),
            "resource": selected_resource,
            "status": "pending",
            "stage": "queued",
            "progress": 0.0,
            "error": "",
            "submitted_at": submitted,
            "started_at": None,
            "finished_at": None,
            "owner": "",
            "lease_expires_at": submitted + self.lease_timeout_sec,
            "cancellation_requested": False,
        }
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                self._expire_locked(connection, now=submitted)
                busy = connection.execute(
                    "SELECT task_id FROM research_tasks WHERE resource = ? "
                    "AND status IN ('pending', 'running') LIMIT 1",
                    (selected_resource,),
                ).fetchone()
                if busy is not None:
                    connection.rollback()
                    raise ResourceBusyError(
                        f"resource {selected_resource} is owned by task {busy['task_id']}"
                    )
                connection.execute(
                    "INSERT INTO research_tasks(task_id, resource, status, owner_token, lease_expires_at, payload_json) "
                    "VALUES (?, ?, ?, '', ?, ?)",
                    (
                        selected_id,
                        selected_resource,
                        "pending",
                        payload["lease_expires_at"],
                        self._encode(payload),
                    ),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise ValueError(f"task_id already exists: {selected_id}") from exc
            finally:
                connection.close()
        return ResearchTask.from_mapping(payload)

    def get(self, task_id: str) -> ResearchTask:
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                self._expire_locked(connection, now=_now())
                row = connection.execute(
                    "SELECT * FROM research_tasks WHERE task_id = ?",
                    (str(task_id),),
                ).fetchone()
                connection.commit()
            finally:
                connection.close()
        if row is None:
            raise TaskNotFoundError(str(task_id))
        return ResearchTask.from_mapping(self._decode(row))

    def start(self, task_id: str, *, owner: str) -> ResearchTask:
        owner_name = str(owner).strip()
        if not owner_name:
            raise ValueError("task owner is required")
        return self._owned_mutation(
            task_id,
            expected_status="pending",
            expected_owner=None,
            new_status="running",
            values={
                "owner": owner_name,
                "stage": "starting",
                "started_at": _now(),
                "lease_expires_at": _now() + self.lease_timeout_sec,
            },
            owner_token=owner_name,
        )

    def heartbeat(self, task_id: str, *, owner: str) -> ResearchTask:
        return self._owned_mutation(
            task_id,
            expected_status="running",
            expected_owner=owner,
            new_status="running",
            values={"lease_expires_at": _now() + self.lease_timeout_sec},
            owner_token=str(owner),
        )

    def update(self, task_id: str, *, owner: str, stage: str, progress: float) -> ResearchTask:
        numeric_progress = float(progress)
        if not 0.0 <= numeric_progress <= 1.0:
            raise ValueError("task progress must be between 0 and 1")
        return self._owned_mutation(
            task_id,
            expected_status="running",
            expected_owner=owner,
            new_status="running",
            values={
                "stage": str(stage),
                "progress": numeric_progress,
                "lease_expires_at": _now() + self.lease_timeout_sec,
            },
            owner_token=str(owner),
        )

    def finish(self, task_id: str, *, owner: str) -> ResearchTask:
        return self._finish(task_id, owner=owner, status="completed", error="")

    def fail(self, task_id: str, *, owner: str, error: str) -> ResearchTask:
        return self._finish(task_id, owner=owner, status="failed", error=str(error))

    def _finish(
        self,
        task_id: str,
        *,
        owner: str,
        status: Literal["completed", "failed"],
        error: str,
    ) -> ResearchTask:
        return self._owned_mutation(
            task_id,
            expected_status="running",
            expected_owner=owner,
            new_status=status,
            values={
                "stage": status,
                "progress": 1.0 if status == "completed" else 0.0,
                "error": error,
                "finished_at": _now(),
                "lease_expires_at": None,
                "owner": "",
            },
            owner_token="",
        )

    def cancel(self, task_id: str, *, reason: str = "cancelled") -> ResearchTask:
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                self._expire_locked(connection, now=_now())
                row = connection.execute(
                    "SELECT * FROM research_tasks WHERE task_id = ?",
                    (str(task_id),),
                ).fetchone()
                if row is None:
                    connection.rollback()
                    raise TaskNotFoundError(str(task_id))
                payload = self._decode(row)
                if payload["status"] in _TERMINAL_STATUSES:
                    connection.commit()
                    return ResearchTask.from_mapping(payload)
                payload.update(
                    {
                        "status": "cancelled",
                        "stage": "cancelled",
                        "error": str(reason),
                        "finished_at": _now(),
                        "lease_expires_at": None,
                        "owner": "",
                        "cancellation_requested": True,
                    }
                )
                connection.execute(
                    "UPDATE research_tasks SET status = 'cancelled', owner_token = '', "
                    "lease_expires_at = NULL, payload_json = ? WHERE task_id = ?",
                    (self._encode(payload), str(task_id)),
                )
                connection.commit()
            finally:
                connection.close()
        return ResearchTask.from_mapping(payload)

    def _owned_mutation(
        self,
        task_id: str,
        *,
        expected_status: str,
        expected_owner: str | None,
        new_status: str,
        values: Mapping[str, Any],
        owner_token: str,
    ) -> ResearchTask:
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                self._expire_locked(connection, now=_now())
                row = connection.execute(
                    "SELECT * FROM research_tasks WHERE task_id = ?",
                    (str(task_id),),
                ).fetchone()
                if row is None:
                    connection.rollback()
                    raise TaskNotFoundError(str(task_id))
                payload = self._decode(row)
                if payload["status"] != expected_status:
                    connection.rollback()
                    raise TaskOwnershipError(
                        f"task {task_id} is {payload['status']}, expected {expected_status}"
                    )
                if expected_owner is not None and str(row["owner_token"]) != str(expected_owner):
                    connection.rollback()
                    raise TaskOwnershipError(f"task ownership lost: {task_id}")
                payload.update(dict(values))
                payload["status"] = new_status
                connection.execute(
                    "UPDATE research_tasks SET status = ?, owner_token = ?, lease_expires_at = ?, "
                    "payload_json = ? WHERE task_id = ?",
                    (
                        new_status,
                        owner_token,
                        payload.get("lease_expires_at"),
                        self._encode(payload),
                        str(task_id),
                    ),
                )
                connection.commit()
            finally:
                connection.close()
        return ResearchTask.from_mapping(payload)


__all__ = [
    "ResearchTask",
    "ResearchTaskCoordinator",
    "ResearchTaskKind",
    "ResearchTaskStatus",
    "ResourceBusyError",
    "TaskNotFoundError",
    "TaskOwnershipError",
]
