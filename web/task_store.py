"""SQLite persistence and transactions for shared Web task state."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from web.restart_state import RESTART_PENDING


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


def _expire_payload(payload: dict[str, Any], *, current_key: str, now: float) -> dict[str, Any]:
    payload["running"] = False
    payload[current_key] = ""
    # Lease expiry is an execution failure, not a user cancellation.  Keeping
    # these states distinct prevents the UI from reporting a lost worker as a
    # successful or intentionally cancelled task.
    payload["cancelled"] = False
    payload["failed"] = True
    payload["error"] = "task owner lease expired"
    started = float(payload.get("start_time", 0.0) or 0.0)
    payload["elapsed_sec"] = round(max(now - started, 0.0), 1) if started > 0 else 0.0
    if "updated_at" in payload:
        payload["updated_at"] = now
    if "finished_at" in payload:
        payload["finished_at"] = now
    if "task_age_sec" in payload:
        payload["task_age_sec"] = payload["elapsed_sec"]
    return payload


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

    @contextmanager
    def _write_transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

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
            self._schema_ready = True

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
        updated_at = _payload_updated_at(payload, float(row["updated_at"]))
        return bool(payload.get("running")) and now - updated_at > self.lease_timeout_sec

    def read(self, state_key: str) -> dict[str, Any] | None:
        now = time.time()
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        payload = self._row_payload(row)
        if not self._is_stale(row, payload, now=now):
            return payload
        return self._expire_if_stale(state_key, now=now)

    def is_active_owner(self, *, state_key: str, owner_token: str, task_id: str) -> bool:
        """Check a worker's owner without renewing the parent's heartbeat."""
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
        finally:
            connection.close()
        if row is None or row["owner_token"] != owner_token or row["task_id"] != task_id:
            return False
        payload = self._row_payload(row)
        return bool(
            payload.get("running")
            and not payload.get("cancellation_requested")
            and not payload.get("worker_connection_lost")
            and not self._is_stale(row, payload, now=time.time())
        )

    def list_task_ids(self, *, state_key_prefix: str, owner_id: str | None = None, limit: int = 30) -> list[str]:
        """Select task identities before callers read and authorize current payloads."""
        query = "SELECT task_id FROM web_task_state WHERE state_key LIKE ?"
        arguments: list[Any] = [state_key_prefix + "%"]
        if owner_id is not None:
            query += " AND json_extract(payload_json, '$.owner_id') = ?"
            arguments.append(owner_id)
        connection = self._connect()
        try:
            rows = connection.execute(
                query + " ORDER BY updated_at DESC, state_key LIMIT ?", [*arguments, limit]
            ).fetchall()
            return [row["task_id"] for row in rows]
        finally:
            connection.close()

    def pending_sandbox_owners(self, *, state_key_prefix: str) -> list[dict[str, str]]:
        """Read the owner identities against which later cleanup is confirmed."""
        connection = self._connect()
        try:
            rows = connection.execute(
                "SELECT state_key, task_id, owner_token FROM web_task_state WHERE state_key LIKE ? "
                "AND json_extract(payload_json, '$.isolation_cleanup_pending') = 1 ORDER BY state_key",
                (state_key_prefix + "%",),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def update_task(
        self, *, state_key: str, task_id: str, transform: Callable[[dict[str, Any]], None]
    ) -> dict[str, Any]:
        """Apply an external request to the current row without worker-lease policy."""
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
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
            connection.commit()
            return payload

    def confirm_sandbox_cleanup(
        self, *, state_key: str, owner_token: str, names: list[str], conflict_error: Callable[[], Exception]
    ) -> None:
        """Clear cleanup markers only for the stopped owner and names that were removed."""
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
            if row is None or row["owner_token"] != owner_token:
                raise conflict_error()
            payload = self._row_payload(row)
            current_names = payload.get("active_sandbox_names") or [payload.get("active_sandbox_name")]
            if payload.get("running") or current_names != names:
                raise conflict_error()
            payload.update(isolation_cleanup_pending=False, active_sandbox_name=None, active_sandbox_names=[])
            self._write_row(
                connection,
                state_key=row["state_key"],
                exclusive_group=row["exclusive_group"],
                current_key=row["current_key"],
                owner_token=row["owner_token"],
                task_id=row["task_id"],
                payload=payload,
                updated_at=time.time(),
            )
            connection.commit()

    def confirm_worker_sandbox_cleanup(
        self,
        *,
        state_key: str,
        task_id: str,
        owner_token: str,
        names: list[str],
        conflict_error: Callable[[], Exception],
    ) -> None:
        """Acknowledge one job without clearing another live worker's ownership."""
        with self._write_transaction() as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
            if row is None or row["owner_token"] != owner_token or row["task_id"] != task_id:
                raise conflict_error()
            payload = self._row_payload(row)
            current = payload.get("active_sandbox_names") or []
            remaining = [name for name in current if name not in names]
            payload.update(active_sandbox_names=remaining, isolation_cleanup_pending=bool(remaining))
            self._write_row(
                connection,
                state_key=state_key,
                exclusive_group=row["exclusive_group"],
                current_key=row["current_key"],
                owner_token=owner_token,
                task_id=task_id,
                payload=payload,
                updated_at=float(row["updated_at"]),
            )

    def owned_sandbox_names(
        self, *, state_key: str, task_id: str, owner_token: str, conflict_error: Callable[[], Exception]
    ) -> list[str]:
        """Read ownership without expiring or renewing a worker's parent lease."""
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
        if row is None or row["task_id"] != task_id or row["owner_token"] != owner_token:
            raise conflict_error()
        names = self._row_payload(row).get("active_sandbox_names") or []
        if type(names) is not list or not all(isinstance(name, str) for name in names):
            raise conflict_error()
        return names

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
            self._write_row(
                connection,
                state_key=state_key,
                exclusive_group=row["exclusive_group"],
                current_key=row["current_key"],
                owner_token=owner_token,
                task_id=task_id,
                payload=payload,
                updated_at=float(row["updated_at"]),
            )

    def request_cancel(
        self,
        *,
        state_key: str,
        task_id: str,
        authorize: Callable[[dict[str, Any]], None] | None,
        status: str | None = None,
    ) -> bool:
        """Authorize and mark a cancellation request in one write transaction.

        A conversation can supply a job ID from its own authorized record. Task-level
        authorization runs inside this transaction. Cancellation preserves the worker heartbeat,
        including for legacy rows that store their only timestamp in SQLite.
        """
        with self._write_transaction() as connection:
            row = connection.execute(
                "SELECT * FROM web_task_state WHERE state_key = ? AND task_id = ?", (state_key, task_id)
            ).fetchone()
            if row is None:
                return False
            payload = self._row_payload(row)
            if authorize is not None:
                authorize(payload)
            if not payload.get("running") or (
                payload.get("cancellation_requested") and (status is None or payload.get("status") == status)
            ):
                return True
            payload["cancellation_requested"] = True
            if status is not None:
                payload["status"] = status
            self._write_row(
                connection,
                state_key=state_key,
                exclusive_group=row["exclusive_group"],
                current_key=row["current_key"],
                owner_token=row["owner_token"],
                task_id=task_id,
                payload=payload,
                updated_at=float(row["updated_at"]),
            )
            return True

    def _expire_if_stale(self, state_key: str, *, now: float) -> dict[str, Any] | None:
        with self._write_transaction() as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = ?", (state_key,)).fetchone()
            if row is None:
                return None
            payload = self._row_payload(row)
            if self._is_stale(row, payload, now=now):
                payload = _expire_payload(payload, current_key=str(row["current_key"]), now=now)
                self._write_row(
                    connection,
                    state_key=str(row["state_key"]),
                    exclusive_group=str(row["exclusive_group"]),
                    current_key=str(row["current_key"]),
                    owner_token=str(row["owner_token"]),
                    task_id=str(row["task_id"]),
                    payload=payload,
                    updated_at=now,
                )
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
    ) -> bool:
        now = time.time()
        with self._write_transaction() as connection:
            rows = connection.execute(
                "SELECT * FROM web_task_state WHERE exclusive_group = ?", (exclusive_group,)
            ).fetchall()
            if RESTART_PENDING.is_set():
                return False
            active = False
            for row in rows:
                current = self._row_payload(row)
                if not bool(current.get("running")):
                    active = active or bool(current.get("isolation_cleanup_pending"))
                    continue
                if self._is_stale(row, current, now=now):
                    expired = _expire_payload(current, current_key=str(row["current_key"]), now=now)
                    self._write_row(
                        connection,
                        state_key=str(row["state_key"]),
                        exclusive_group=str(row["exclusive_group"]),
                        current_key=str(row["current_key"]),
                        owner_token=str(row["owner_token"]),
                        task_id=str(row["task_id"]),
                        payload=expired,
                        updated_at=now,
                    )
                    active = active or bool(expired.get("isolation_cleanup_pending"))
                else:
                    active = True
            if active:
                return False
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
            if self._is_stale(row, payload, now=time.time()):
                payload = _expire_payload(payload, current_key=str(row["current_key"]), now=time.time())
                self._write_row(
                    connection,
                    state_key=str(row["state_key"]),
                    exclusive_group=str(row["exclusive_group"]),
                    current_key=str(row["current_key"]),
                    owner_token=str(row["owner_token"]),
                    task_id=str(row["task_id"]),
                    payload=payload,
                    updated_at=float(payload.get("updated_at") or time.time()),
                )
                return None
            transform(payload)
            updated_at = time.time()
            if "updated_at" in payload:
                payload["updated_at"] = updated_at
            if not bool(payload.get("running")) and "finished_at" in payload:
                payload["finished_at"] = updated_at
            self._write_row(
                connection,
                state_key=state_key,
                exclusive_group=str(row["exclusive_group"]),
                current_key=str(row["current_key"]),
                owner_token=owner_token,
                task_id=task_id,
                payload=payload,
                updated_at=updated_at,
            )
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
                stale = bool(current.get("running")) and self._is_stale(row, current, now=now)
                if stale:
                    current = _expire_payload(current, current_key=str(row["current_key"]), now=now)
                    self._write_row(
                        connection,
                        state_key=str(row["state_key"]),
                        exclusive_group=str(row["exclusive_group"]),
                        current_key=str(row["current_key"]),
                        owner_token=str(row["owner_token"]),
                        task_id=str(row["task_id"]),
                        payload=current,
                        updated_at=now,
                    )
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
