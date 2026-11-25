"""SQLite persistence and transactions for shared Web task state."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from web.restart_state import RESTART_PENDING
from web.task_transactions import task_write_transaction

# Filter definite terminal rows. Legacy payloads that SQLite cannot classify
# still go through the existing decoder and lease checks.
_ACTIVE_CANDIDATE = """
CASE
    WHEN json_valid(payload_json) = 0 THEN 1
    WHEN json_type(payload_json) <> 'object' THEN 1
    ELSE coalesce(json_extract(payload_json, '$.running'), 0) <> 0
        OR coalesce(json_extract(payload_json, '$.isolation_cleanup_pending'), 0) <> 0
END
"""
_ACTIVE_GROUP_INDEX = "web_task_state_active_group_idx"
_ACTIVE_RECENT_INDEX = "web_task_state_active_recent_idx"
_LEASE_EXPIRED = "task owner lease expired"


def _json_default(value: object) -> object:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=lambda item: str(item).casefold())
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return item()
        except (TypeError, ValueError):
            pass
    return str(value)


def _encode_payload(payload: Mapping[str, Any]) -> str:
    return json.dumps(dict(payload), ensure_ascii=True, separators=(",", ":"), sort_keys=True, default=_json_default)


def _decode_payload(raw: object) -> dict[str, Any]:
    try:
        payload = json.loads(str(raw or "{}"))
    except json.JSONDecodeError as exc:
        raise RuntimeError("Web task-state database contains invalid JSON") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Web task-state payload must be an object")
    return payload


def _payload_updated_at(payload: Mapping[str, Any], fallback: float) -> float:
    try:
        return float(payload.get("updated_at", fallback) or fallback)
    except (TypeError, ValueError):
        return float(fallback)


def _expire_payload(payload: dict[str, Any], *, current_key: str, now: float) -> None:
    payload["running"] = False
    payload[current_key] = ""
    # Lease expiry is an execution failure, not a user cancellation.  Keeping
    # these states distinct prevents the UI from reporting a lost worker as a
    # successful or intentionally cancelled task.
    payload["cancelled"] = False
    payload["failed"] = True
    payload["status"] = "failed"
    payload["error"] = _LEASE_EXPIRED
    started = float(payload.get("start_time", 0.0) or 0.0)
    payload["elapsed_sec"] = round(max(now - started, 0.0), 1) if started > 0 else 0.0
    if "updated_at" in payload:
        payload["updated_at"] = now
    if "finished_at" in payload:
        payload["finished_at"] = now
    if "task_age_sec" in payload:
        payload["task_age_sec"] = payload["elapsed_sec"]


@dataclass(frozen=True, slots=True)
class TaskRecord:
    state_key: str
    task_id: str
    owner_token: str = field(repr=False)
    payload: dict[str, Any]


class SQLiteTaskStore:
    """Transactional task records shared by all local Web worker processes."""

    def __init__(self, path: Path, *, lease_timeout_sec: float) -> None:
        self.path = Path(path).resolve()
        self.lease_timeout_sec = float(lease_timeout_sec)
        # TaskLease.publish holds the SQLite write transaction until output
        # files and the cache pointer are published. Concurrent heartbeats and
        # progress writes must wait for that owned publication to finish.
        self.busy_timeout_ms = max(30_000, int(self.lease_timeout_sec * 1000))
        self._schema_lock = threading.Lock()
        self._schema_ready = False

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=self.busy_timeout_ms / 1000.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms}")
        self._ensure_schema(connection)
        return connection

    def connection(self, *, write: bool = False) -> AbstractContextManager[sqlite3.Connection]:
        """Share the task database and transaction with a domain's own records."""
        return self._write_transaction() if write else closing(self._connect())

    def _write_transaction(self) -> AbstractContextManager[sqlite3.Connection]:
        return task_write_transaction(self._connect)

    def _ensure_schema(self, connection: sqlite3.Connection) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            # Switching a brand-new database to WAL takes an exclusive lock.
            # Multiple worker processes can reach the first connection at the
            # same time, so retry the schema statements across that short
            # initialization window instead of leaking ``database is locked``.
            self._execute_schema_statement(connection, "PRAGMA journal_mode = WAL")
            self._execute_schema_statement(connection, "PRAGMA synchronous = NORMAL")
            self._execute_schema_statement(
                connection,
                """
                CREATE TABLE IF NOT EXISTS web_task_state (
                    state_key TEXT PRIMARY KEY,
                    exclusive_group TEXT NOT NULL,
                    current_key TEXT NOT NULL,
                    owner_token TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """,
            )
            self._execute_schema_statement(
                connection,
                """
                CREATE INDEX IF NOT EXISTS web_task_state_group_idx
                ON web_task_state (exclusive_group)
                """,
            )
            self._execute_schema_statement(
                connection,
                f"CREATE INDEX IF NOT EXISTS {_ACTIVE_GROUP_INDEX} "
                f"ON web_task_state (exclusive_group, updated_at, state_key) WHERE {_ACTIVE_CANDIDATE}",
            )
            self._execute_schema_statement(
                connection,
                f"CREATE INDEX IF NOT EXISTS {_ACTIVE_RECENT_INDEX} "
                f"ON web_task_state (updated_at DESC, state_key) WHERE {_ACTIVE_CANDIDATE}",
            )
            self._repair_legacy_expiry(connection)
            self._schema_ready = True

    def _repair_legacy_expiry(self, connection: sqlite3.Connection) -> None:
        """Repair old expiry records once, preserving their lease and history timestamps."""
        self._execute_schema_statement(
            connection, "CREATE TABLE IF NOT EXISTS web_task_state_migrations (name TEXT PRIMARY KEY)"
        )
        migration = ("expired_status_v1",)
        if connection.execute("SELECT 1 FROM web_task_state_migrations WHERE name = ?", migration).fetchone():
            return
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            claimed = connection.execute("INSERT OR IGNORE INTO web_task_state_migrations(name) VALUES (?)", migration)
            if claimed.rowcount:
                connection.execute(
                    """
                    UPDATE web_task_state SET payload_json = json_set(payload_json, '$.status', 'failed')
                    WHERE CASE WHEN json_valid(payload_json) THEN
                        json_extract(payload_json, '$.running') = 0 AND json_extract(payload_json, '$.failed') = 1
                        AND coalesce(json_extract(payload_json, '$.cancelled'), 0) = 0
                        AND json_extract(payload_json, '$.error') = ? AND json_extract(payload_json, '$.status') IS NOT 'failed'
                    ELSE 0 END
                    """,
                    (_LEASE_EXPIRED,),
                )

    @staticmethod
    def _execute_schema_statement(connection: sqlite3.Connection, statement: str) -> None:
        delays = (0.01, 0.025, 0.05, 0.1, 0.2, 0.4, 0.8)
        for attempt, delay in enumerate((*delays, None)):
            try:
                connection.execute(statement)
                return
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).casefold() or delay is None:
                    raise
                time.sleep(delay)

    @staticmethod
    def _row_payload(row: sqlite3.Row) -> dict[str, Any]:
        return _decode_payload(row["payload_json"])

    def _write_row(
        self,
        connection: sqlite3.Connection,
        *,
        state_key: str,
        exclusive_group: str,
        current_key: str,
        owner_token: str,
        task_id: str,
        payload: Mapping[str, Any],
        updated_at: float,
    ) -> None:
        connection.execute(
            """
            INSERT INTO web_task_state (
                state_key, exclusive_group, current_key, owner_token,
                task_id, payload_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(state_key) DO UPDATE SET
                exclusive_group = excluded.exclusive_group,
                current_key = excluded.current_key,
                owner_token = excluded.owner_token,
                task_id = excluded.task_id,
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (
                state_key,
                exclusive_group,
                current_key,
                owner_token,
                task_id,
                _encode_payload(payload),
                float(updated_at),
            ),
        )

    def _is_stale(self, row: sqlite3.Row, payload: Mapping[str, Any], *, now: float) -> bool:
        if not payload.get("running"):
            return False
        updated_at = _payload_updated_at(payload, float(row["updated_at"]))
        return now - updated_at > self.lease_timeout_sec

    @staticmethod
    def _write_payload(
        connection: sqlite3.Connection,
        row: sqlite3.Row | Mapping[str, Any],
        payload: Mapping[str, Any],
        *,
        updated_at: float | None,
    ) -> None:
        connection.execute(
            "UPDATE web_task_state SET payload_json = ?, updated_at = coalesce(?, updated_at) "
            "WHERE state_key = ? AND task_id = ? AND owner_token = ?",
            (_encode_payload(payload), updated_at, row["state_key"], row["task_id"], row["owner_token"]),
        )

    def _expire_row(
        self, connection: sqlite3.Connection, row: sqlite3.Row, payload: dict[str, Any], *, now: float
    ) -> None:
        _expire_payload(payload, current_key=str(row["current_key"]), now=now)
        self._write_payload(connection, row, payload, updated_at=now)

    def _active_group_records(self, connection: sqlite3.Connection, *, exclusive_group: str) -> list[TaskRecord]:
        rows = connection.execute(
            f"SELECT * FROM web_task_state INDEXED BY {_ACTIVE_GROUP_INDEX} "
            f"WHERE exclusive_group = ? AND ({_ACTIVE_CANDIDATE}) ORDER BY updated_at, state_key",
            (exclusive_group,),
        ).fetchall()
        now = time.time()
        active = []
        for row in rows:
            payload = self._row_payload(row)
            if self._is_stale(row, payload, now=now):
                self._expire_row(connection, row, payload, now=now)
            if payload.get("running") or payload.get("isolation_cleanup_pending"):
                active.append(TaskRecord(row["state_key"], row["task_id"], row["owner_token"], payload))
        return active

    def running_records(self, connection: sqlite3.Connection, *, exclusive_group: str) -> list[TaskRecord]:
        """Reconcile expired rows and return live workers in the caller's write transaction."""
        return [
            record
            for record in self._active_group_records(connection, exclusive_group=exclusive_group)
            if record.payload.get("running")
        ]

    def read(self, state_key: str) -> dict[str, Any] | None:
        now = time.time()
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        payload, stale = self.snapshot_payload(row, now=now)
        if not stale:
            return payload
        return self._expire_if_stale(state_key, now=now)

    def snapshot_payload(self, row: sqlite3.Row, *, now: float) -> tuple[dict[str, Any], bool]:
        """Decode an observed row and report whether its lease needs rechecking."""
        payload = self._row_payload(row)
        return payload, self._is_stale(row, payload, now=now)

    def latest_running_payload(self, *, state_key_prefix: str) -> dict[str, Any] | None:
        """Read the latest live task and recheck possible expiry in a write transaction."""
        with self.connection() as connection:
            rows = connection.execute(
                f"SELECT * FROM web_task_state INDEXED BY {_ACTIVE_RECENT_INDEX} "
                f"WHERE state_key LIKE ? AND ({_ACTIVE_CANDIDATE}) ORDER BY updated_at DESC, state_key",
                (state_key_prefix + "%",),
            ).fetchall()

        now = time.time()
        for row in rows:
            snapshot, stale = self.snapshot_payload(row, now=now)
            payload = self._expire_if_stale(row["state_key"], now=now) if stale else snapshot
            if payload and payload.get("running"):
                return payload
        return None

    def is_active_owner(self, *, state_key: str, owner_token: str, task_id: str) -> bool:
        """Check a worker's owner without renewing the parent's heartbeat."""
        with self.connection() as connection:
            payload = self.read_owned(connection, state_key=state_key, task_id=task_id, owner_token=owner_token)
        return bool(
            payload is not None
            and not payload.get("cancellation_requested")
            and not payload.get("worker_connection_lost")
        )

    @staticmethod
    def _record_row(connection: sqlite3.Connection, *, state_key: str, task_id: str) -> sqlite3.Row | None:
        return connection.execute(
            "SELECT * FROM web_task_state WHERE state_key = ? AND task_id = ?", (state_key, task_id)
        ).fetchone()

    def read_record(
        self,
        connection: sqlite3.Connection,
        *,
        state_key: str,
        task_id: str,
        owner_token: str | None = None,
        expire_stale: bool = False,
    ) -> TaskRecord | None:
        """Read the current identity. Reconcile expiry only inside the caller's write transaction."""
        if expire_stale and not connection.in_transaction:
            raise ValueError("lease expiry reconciliation requires a transaction")
        row = self._record_row(connection, state_key=state_key, task_id=task_id)
        if row is None or (owner_token is not None and row["owner_token"] != owner_token):
            return None
        payload = self._row_payload(row)
        if expire_stale:
            now = time.time()
            if self._is_stale(row, payload, now=now):
                self._expire_row(connection, row, payload, now=now)
        return TaskRecord(state_key, task_id, row["owner_token"], payload)

    def write_record(
        self, connection: sqlite3.Connection, record: TaskRecord, *, preserve_heartbeat: bool = False
    ) -> None:
        """Persist a record read in this write transaction. Cleanup acknowledgements can retain its timestamp."""
        identity = {"state_key": record.state_key, "task_id": record.task_id, "owner_token": record.owner_token}
        self._write_payload(
            connection, identity, record.payload, updated_at=None if preserve_heartbeat else time.time()
        )

    def read_owned(
        self, connection: sqlite3.Connection, *, state_key: str, task_id: str, owner_token: str
    ) -> dict[str, Any] | None:
        """Check ownership in a transaction without advancing the heartbeat."""
        row = self._record_row(connection, state_key=state_key, task_id=task_id)
        if row is None or row["owner_token"] != owner_token:
            return None
        payload = self._row_payload(row)
        if not payload.get("running") or self._is_stale(row, payload, now=time.time()):
            return None
        return payload

    def list_task_ids(self, *, state_key_prefix: str, limit: int = 30) -> list[str]:
        """Select task identities in newest-first order."""
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT task_id FROM web_task_state WHERE state_key LIKE ? ORDER BY updated_at DESC, state_key LIMIT ?",
                (state_key_prefix + "%", limit),
            )
            return [row["task_id"] for row in rows]

    def flagged_owners(self, *, state_key_prefix: str, flag: str) -> list[dict[str, str]]:
        """List identities for a persisted boolean flag. A later mutation must recheck the owner."""
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT state_key, task_id, owner_token FROM web_task_state WHERE state_key LIKE ? "
                "AND json_extract(payload_json, ?) = 1 ORDER BY state_key",
                (state_key_prefix + "%", "$." + flag),
            ).fetchall()
            return [dict(row) for row in rows]

    def update_task(
        self, *, state_key: str, task_id: str, transform: Callable[[dict[str, Any]], None]
    ) -> dict[str, Any]:
        """Apply an external request to the current row without worker-lease policy."""
        with self._write_transaction() as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
            payload = self._row_payload(row)
            transform(payload)
            self._write_row(
                connection,
                state_key=row["state_key"],
                exclusive_group=row["exclusive_group"],
                current_key=row["current_key"],
                owner_token=row["owner_token"],
                task_id=task_id,
                payload=payload,
                updated_at=time.time(),
            )
            return payload

    def fail_worker_connection(self, *, state_key: str, task_id: str, owner_token: str) -> None:
        """A live parent's pipe loss is an execution failure, never a user cancel."""
        with self._write_transaction() as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
            if row is None or row["task_id"] != task_id or row["owner_token"] != owner_token:
                return
            payload = self._row_payload(row)
            now = time.time()
            if (
                not payload.get("running")
                or payload.get("cancellation_requested")
                or self._is_stale(row, payload, now=now)
            ):
                return
            # Keep maintenance exclusion until the coordinator has reaped all
            # workers. This event revokes publication without renewing a lease.
            payload.update(worker_connection_lost=True, failed=True, error="worker control connection lost")
            self._write_payload(connection, row, payload, updated_at=float(row["updated_at"]))

    def request_cancel(
        self,
        *,
        state_key: str,
        task_id: str,
        authorize: Callable[[dict[str, Any]], None] | None,
        status: str | None = None,
        expire_before_request: bool = False,
    ) -> bool:
        """Authorize and mark a cancellation request in one write transaction.

        A conversation can supply a job ID from its own authorized record. Task-level
        authorization runs inside this transaction. The queue reconciles expired tasks first.
        A cancellation request preserves the heartbeat, including rows whose timestamp is only in SQLite.
        """
        with self._write_transaction() as connection:
            row = self._record_row(connection, state_key=state_key, task_id=task_id)
            if row is None:
                return False
            payload = self._row_payload(row)
            if authorize is not None:
                authorize(payload)
            if expire_before_request:
                now = time.time()
                if self._is_stale(row, payload, now=now):
                    self._expire_row(connection, row, payload, now=now)
                    return True
            if not payload.get("running") or (
                payload.get("cancellation_requested") and (status is None or payload.get("status") == status)
            ):
                return True
            payload["cancellation_requested"] = True
            if status is not None:
                payload["status"] = status
            self._write_payload(connection, row, payload, updated_at=float(row["updated_at"]))
            return True

    def _expire_if_stale(self, state_key: str, *, now: float) -> dict[str, Any] | None:
        with self._write_transaction() as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
            if row is None:
                return None
            payload = self._row_payload(row)
            if self._is_stale(row, payload, now=now):
                self._expire_row(connection, row, payload, now=now)
            return payload

    def try_start(
        self,
        *,
        state_key: str,
        exclusive_group: str,
        current_key: str,
        owner_token: str,
        task_id: str,
        payload: Mapping[str, Any],
        admit: Callable[[list[TaskRecord]], None] | None = None,
    ) -> bool:
        """Register a lease under the exclusive group or a queue's admission policy."""
        with self._write_transaction() as connection:
            if RESTART_PENDING.is_set():
                return False
            if admit is None:
                if self._active_group_records(connection, exclusive_group=exclusive_group):
                    return False
            else:
                admit(self.running_records(connection, exclusive_group=exclusive_group))
            now = time.time()
            started = dict(payload)
            if "updated_at" in started:
                started["updated_at"] = now
            self._write_row(
                connection,
                state_key=state_key,
                exclusive_group=exclusive_group,
                current_key=current_key,
                owner_token=owner_token,
                task_id=task_id,
                payload=started,
                updated_at=now,
            )
            return True

    def mutate(
        self, *, state_key: str, owner_token: str, task_id: str, transform: Callable[[dict[str, Any]], None]
    ) -> dict[str, Any] | None:
        with self._write_transaction() as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
            if row is None or str(row["owner_token"]) != owner_token or str(row["task_id"]) != task_id:
                return None
            payload = self._row_payload(row)
            if not bool(payload.get("running")):
                return None
            now = time.time()
            if self._is_stale(row, payload, now=now):
                self._expire_row(connection, row, payload, now=now)
                return None
            transform(payload)
            updated_at = time.time()
            if "updated_at" in payload:
                payload["updated_at"] = updated_at
            if not bool(payload.get("running")) and "finished_at" in payload:
                payload["finished_at"] = updated_at
            self._write_payload(connection, row, payload, updated_at=updated_at)
            return payload

    def replace(
        self,
        *,
        state_key: str,
        exclusive_group: str,
        current_key: str,
        owner_token: str,
        task_id: str,
        payload: Mapping[str, Any],
        expected_owner_token: str = "",
        expected_task_id: str = "",
    ) -> bool:
        now = time.time()
        with self._write_transaction() as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
            if row is not None:
                current = self._row_payload(row)
                stale = self._is_stale(row, current, now=now)
                if stale:
                    self._expire_row(connection, row, current, now=now)
                if expected_owner_token or expected_task_id:
                    if stale or (
                        str(row["owner_token"]) != expected_owner_token or str(row["task_id"]) != expected_task_id
                    ):
                        return False
                elif bool(current.get("running")):
                    return False
            self._write_row(
                connection,
                state_key=state_key,
                exclusive_group=exclusive_group,
                current_key=current_key,
                owner_token=owner_token,
                task_id=task_id,
                payload=payload,
                updated_at=now,
            )
            return True


__all__ = ["SQLiteTaskStore"]
