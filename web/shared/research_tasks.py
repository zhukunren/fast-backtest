"""Typed SQLite research tasks with one explicit heavy-resource lease."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from web.tasks.transactions import task_write_transaction

ResearchTaskKind = Literal["strategy_backtest", "factor_evaluation"]
ResearchTaskStatus = Literal["pending", "running", "completed", "failed", "cancelled", "timed_out"]
_KINDS = frozenset({"strategy_backtest", "factor_evaluation"})
_TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled", "timed_out"})


class ResourceBusyError(RuntimeError):
    """The requested heavy resource already has an active task."""


class TaskNotFoundError(LookupError):
    """No task exists for the requested id."""


class TaskOwnershipError(RuntimeError):
    """A worker attempted to mutate a task it does not own."""


def _now() -> float:
    return time.time()


def _terminal_fields(status: str, *, error: str, now: float) -> dict[str, Any]:
    return {
        "status": status,
        "stage": status,
        "error": error,
        "finished_at": now,
        "lease_expires_at": None,
        "owner": "",
    }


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
            lease_expires_at=(None if payload.get("lease_expires_at") is None else float(payload["lease_expires_at"])),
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
        with closing(self._connect()) as connection:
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
                "CREATE INDEX IF NOT EXISTS research_tasks_resource_status ON research_tasks(resource, status)"
            )

    @staticmethod
    def _encode(payload: Mapping[str, Any]) -> str:
        return json.dumps(dict(payload), ensure_ascii=True, sort_keys=True, separators=(",", ":"))

    @staticmethod
    def _decode(row: sqlite3.Row) -> dict[str, Any]:
        payload = json.loads(str(row["payload_json"]))
        if not isinstance(payload, dict):
            raise RuntimeError("research task payload is not an object")
        return payload

    def _write_task(
        self, connection: sqlite3.Connection, task_id: str, payload: dict[str, Any], *, owner_token: str
    ) -> None:
        connection.execute(
            "UPDATE research_tasks SET status = ?, owner_token = ?, lease_expires_at = ?, payload_json = ? "
            "WHERE task_id = ?",
            (payload["status"], owner_token, payload.get("lease_expires_at"), self._encode(payload), task_id),
        )

    def _row_after_expiry(self, connection: sqlite3.Connection, task_id: str) -> sqlite3.Row | None:
        self._expire_locked(connection, now=_now())
        return connection.execute("SELECT * FROM research_tasks WHERE task_id = ?", (str(task_id),)).fetchone()

    def _expire_locked(self, connection: sqlite3.Connection, *, now: float) -> None:
        rows = connection.execute(
            "SELECT * FROM research_tasks WHERE status IN ('pending', 'running') "
            "AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?",
            (now,),
        ).fetchall()
        for row in rows:
            payload = self._decode(row)
            payload.update(_terminal_fields("timed_out", error="resource lease expired", now=now))
            self._write_task(connection, str(row["task_id"]), payload, owner_token="")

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
        try:
            with self._lock, task_write_transaction(self._connect) as connection:
                self._expire_locked(connection, now=submitted)
                busy = connection.execute(
                    "SELECT task_id FROM research_tasks WHERE resource = ? "
                    "AND status IN ('pending', 'running') LIMIT 1",
                    (selected_resource,),
                ).fetchone()
                if busy is not None:
                    raise ResourceBusyError(f"resource {selected_resource} is owned by task {busy['task_id']}")
                connection.execute(
                    "INSERT INTO research_tasks(task_id, resource, status, owner_token, lease_expires_at, payload_json) "
                    "VALUES (?, ?, ?, '', ?, ?)",
                    (selected_id, selected_resource, "pending", payload["lease_expires_at"], self._encode(payload)),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"task_id already exists: {selected_id}") from exc
        return ResearchTask.from_mapping(payload)

    def get(self, task_id: str) -> ResearchTask:
        with self._lock, task_write_transaction(self._connect) as connection:
            row = self._row_after_expiry(connection, task_id)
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
            values={
                "status": "running",
                "owner": owner_name,
                "stage": "starting",
                "started_at": _now(),
                "lease_expires_at": _now() + self.lease_timeout_sec,
            },
        )

    def heartbeat(self, task_id: str, *, owner: str) -> ResearchTask:
        return self._owned_mutation(
            task_id,
            expected_status="running",
            expected_owner=owner,
            values={"lease_expires_at": _now() + self.lease_timeout_sec},
        )

    def update(self, task_id: str, *, owner: str, stage: str, progress: float) -> ResearchTask:
        numeric_progress = float(progress)
        if not 0.0 <= numeric_progress <= 1.0:
            raise ValueError("task progress must be between 0 and 1")
        return self._owned_mutation(
            task_id,
            expected_status="running",
            expected_owner=owner,
            values={
                "stage": str(stage),
                "progress": numeric_progress,
                "lease_expires_at": _now() + self.lease_timeout_sec,
            },
        )

    def finish(self, task_id: str, *, owner: str) -> ResearchTask:
        return self._finish(task_id, owner=owner, status="completed", error="")

    def fail(self, task_id: str, *, owner: str, error: str) -> ResearchTask:
        return self._finish(task_id, owner=owner, status="failed", error=str(error))

    def _finish(self, task_id: str, *, owner: str, status: Literal["completed", "failed"], error: str) -> ResearchTask:
        return self._owned_mutation(
            task_id,
            expected_status="running",
            expected_owner=owner,
            values={
                **_terminal_fields(status, error=error, now=_now()),
                "progress": 1.0 if status == "completed" else 0.0,
            },
        )

    def cancel(self, task_id: str, *, reason: str = "cancelled") -> ResearchTask:
        with self._lock, task_write_transaction(self._connect) as connection:
            row = self._row_after_expiry(connection, task_id)
            if row is None:
                raise TaskNotFoundError(str(task_id))
            payload = self._decode(row)
            if payload["status"] not in _TERMINAL_STATUSES:
                payload.update(_terminal_fields("cancelled", error=str(reason), now=_now()))
                payload["cancellation_requested"] = True
                self._write_task(connection, str(task_id), payload, owner_token="")
        return ResearchTask.from_mapping(payload)

    def _owned_mutation(
        self, task_id: str, *, expected_status: str, expected_owner: str | None, values: Mapping[str, Any]
    ) -> ResearchTask:
        with self._lock, task_write_transaction(self._connect) as connection:
            row = self._row_after_expiry(connection, task_id)
            if row is None:
                raise TaskNotFoundError(str(task_id))
            payload = self._decode(row)
            if payload["status"] != expected_status:
                raise TaskOwnershipError(f"task {task_id} is {payload['status']}, expected {expected_status}")
            if expected_owner is not None and str(row["owner_token"]) != str(expected_owner):
                raise TaskOwnershipError(f"task ownership lost: {task_id}")
            payload.update(values)
            self._write_task(
                connection, str(task_id), payload, owner_token=str(values.get("owner", row["owner_token"]))
            )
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
