"""State, artifact paths, and ownership checks for Codex runs."""

from __future__ import annotations

import os
import re
import socket
import threading
import time
from pathlib import Path
from sqlite3 import Connection
from typing import TYPE_CHECKING

from core.runtime.artifact_paths import cache_root, temporary_workspace_dir
from web.domains.codex.execution.process_resources import ROOT
from web.domains.codex.requests.identity import OPERATOR, CodexPrincipal
from web.domains.codex.sessions.conversation_store import unlink_run_from_conversations
from web.tasks.progress import TaskOwnershipError, create_web_progress_state
from web.tasks.store import SQLiteTaskStore, TaskRecord

if TYPE_CHECKING:
    from web.domains.codex.sessions.activity import RunActivity

TERMINAL_STATUSES = frozenset({"qualified", "validated", "unmet", "failed", "cancelled"})
PREFIX = "codex-run:"
ID_PATTERN = re.compile(r"^codex-[0-9a-f]{32}$")
_HISTORY_SCOPE = f"state_key GLOB '{PREFIX}*'"
_HISTORY_INDEX = "codex_run_history_recent_idx"


class CodexRequestError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class Cancelled(RuntimeError):
    pass


def pending_strategy_save(task, request):
    needs_save = (
        task.get("research_mode") == "native_tools"
        and task.get("status") == "qualified"
        and request.get("run_mode") == "curve"
    )
    saved = task.get("save_status") == "saved" and task.get("saved_strategy") and task.get("saved_revision")
    return bool(needs_save and not saved)


def run_state(task_id: str):
    if not ID_PATTERN.fullmatch(task_id):
        raise CodexRequestError("任务不存在", 404)
    return create_web_progress_state(state_key=PREFIX + task_id, current_key="current", include_error=True)


def _authorize_task(payload: dict, principal: CodexPrincipal) -> None:
    if not principal.operator and payload.get("owner_id") != principal.user_id:
        raise CodexRequestError("任务不存在", 404)


def _project_run(payload: dict, principal: CodexPrincipal, *, now: float) -> dict:
    _authorize_task(payload, principal)
    if payload.get("failed") and payload.get("running") is False:
        payload["status"] = "failed"
    if payload.get("running"):
        payload["elapsed_sec"] = round(now - payload["start_time"], 1)
    return payload


def get_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    state = run_state(task_id)
    with state.task_store.connection() as connection:
        if run_is_deleted(connection, task_id):
            raise CodexRequestError("任务不存在", 404)
    payload = state.read()
    if payload is None:
        raise CodexRequestError("任务不存在", 404)
    return _project_run(payload, principal, now=time.time())


def list_runs(*, principal: CodexPrincipal = OPERATOR) -> list[dict]:
    store = run_state("codex-" + "0" * 32).task_store
    # Walk recent rows in order so LIMIT can stop before sorting the full history.
    query = (
        f"SELECT task.* FROM web_task_state AS task INDEXED BY {_HISTORY_INDEX} WHERE {_HISTORY_SCOPE} "
        "AND NOT EXISTS (SELECT 1 FROM codex_deleted_runs AS deleted WHERE deleted.task_id = task.task_id)"
    )
    arguments = () if principal.operator else (principal.user_id,)
    if not principal.operator:
        query += " AND json_extract(task.payload_json, '$.owner_id') = ?"
    query += " ORDER BY task.updated_at DESC, task.state_key LIMIT 30"

    with store.connection() as connection:
        _ensure_deleted_runs(connection)
        connection.execute(
            f"CREATE INDEX IF NOT EXISTS {_HISTORY_INDEX} "
            f"ON web_task_state (updated_at DESC, state_key, task_id) WHERE {_HISTORY_SCOPE}"
        )
        rows = connection.execute(query, arguments).fetchall()

    now = time.time()
    history = []
    for row in rows:
        task_id = row["task_id"]
        if not ID_PATTERN.fullmatch(task_id) or row["state_key"] != PREFIX + task_id:
            continue
        payload, stale = store.snapshot_payload(row, now=now)
        try:
            # Recheck the current lease and tombstone only for a potentially expired row.
            run = get_run(task_id, principal=principal) if stale else _project_run(payload, principal, now=now)
        except CodexRequestError as exc:
            if exc.status_code != 404:
                raise
            continue
        history.append(run)
    return history


def cancel_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    state = run_state(task_id)
    if not state.request_cancel(
        task_id=task_id, authorize=lambda payload: _authorize_task(payload, principal), status="cancelling"
    ):
        raise CodexRequestError("任务不存在", 404)
    return get_run(task_id, principal=principal)


def paths(task_id: str) -> tuple[Path, Path]:
    run_state(task_id)
    slug = "web_" + task_id.removeprefix("codex-")
    root = temporary_workspace_dir("codex-candidates", task_id)
    artifacts = cache_root() / "codex-artifacts" / task_id
    if root.is_relative_to(ROOT) or artifacts.is_relative_to(ROOT):
        raise CodexRequestError("Codex 候选与产物目录必须位于项目目录外", 503)
    # Legacy evidence remains readable; every newly created task uses the
    # independent artifact namespace. No old SDK conversation is resumed.
    task = get_run(task_id)
    if task.get("artifact_storage_version") != 2:
        artifacts = ROOT / "output/codex_web_runs" / task_id
    return root / (slug + ".py"), artifacts


def checkpoint(lease) -> None:
    lease.checkpoint()
    task = get_run(lease.task_id)
    if task.get("cancellation_requested"):
        raise Cancelled("用户取消了策略生成")
    if task.get("strategy_id"):
        from web.strategies.artifact_store import current_revision

        if current_revision(CodexPrincipal(task["owner_id"]), task["strategy_id"]) != task.get("strategy_revision"):
            raise Cancelled("策略版本已变化，本轮结果不再发布。")


def finish(lease, status: str, *, activity: RunActivity | None = None, **values) -> str:
    def terminate(payload: dict) -> None:
        final_status = "cancelled" if payload.get("cancellation_requested") else status
        payload.update(
            values,
            running=False,
            status=final_status,
            failed=final_status == "failed",
            cancelled=final_status == "cancelled",
            current="",
            finished_at=time.time(),
        )
        if final_status == "cancelled":
            payload["error"] = (
                "用户取消了策略生成" if payload.get("cancellation_requested") else values.get("error", "任务已停止")
            )
        payload["elapsed_sec"] = round(time.time() - payload["start_time"], 1)
        if activity is not None:
            text = payload.get("error") or {
                "qualified": "任务完成，目标达成",
                "validated": "任务完成，单股验证通过",
            }.get(final_status, "研究结束，未达目标")
            payload.update(activity.record("finished", text))

    # Decide cancellation and terminal state under the same owner transaction.
    finished = lease.mutate(terminate)
    lease.stop_heartbeat()
    return finished["status"]


def finalize(lease, status: str, *, error: str, activity: RunActivity | None = None) -> str | None:
    """Commit the terminal result only while the worker still owns its task."""
    try:
        try:
            checkpoint(lease)
        except Cancelled as exc:
            status, error = "cancelled", str(exc)
        return finish(lease, status, error=error, activity=activity)
    except TaskOwnershipError:
        # Ownership can change after the checkpoint but before the terminal transaction.
        return None


def _ensure_deleted_runs(connection) -> None:
    connection.execute(
        "CREATE TABLE IF NOT EXISTS codex_deleted_runs (task_id TEXT PRIMARY KEY, deleted_at REAL NOT NULL)"
    )


def _has_deletion_marker(connection: Connection, task_id: str) -> bool:
    return connection.execute("SELECT 1 FROM codex_deleted_runs WHERE task_id = ?", (task_id,)).fetchone() is not None


def run_is_deleted(connection, task_id: str) -> bool:
    _ensure_deleted_runs(connection)
    return _has_deletion_marker(connection, task_id)


def read_run_record(store: SQLiteTaskStore, connection: Connection, task_id: str) -> TaskRecord | None:
    """Read an undeleted task inside the caller's conversation or deletion transaction."""
    if run_is_deleted(connection, task_id):
        return None
    return store.read_record(connection, state_key=PREFIX + task_id, task_id=task_id)


def _run_execution_may_be_active(task_id: str, owner_token: str, payload: dict) -> bool:
    if any(thread.name == task_id and thread.is_alive() for thread in threading.enumerate()):
        return True
    if payload.get("error") != "task owner lease expired":
        return False
    # A read can expire the lease before its worker reaches the next checkpoint.
    # Fail closed for an expired owner in another live process or on another host.
    parts = owner_token.split(":")
    if len(parts) != 3 or parts[0] != socket.gethostname() or not parts[1].isdigit():
        return True
    pid = int(parts[1])
    if pid == os.getpid():
        return False
    import psutil

    return psutil.pid_exists(pid)


def delete_run(task_id: str, *, principal: CodexPrincipal = OPERATOR) -> dict:
    store = run_state(task_id).task_store
    with store.connection(write=True) as connection:
        record = read_run_record(store, connection, task_id)
        if record is None:
            raise CodexRequestError("任务不存在", 404)
        payload = record.payload
        _authorize_task(payload, principal)
        status = "failed" if payload.get("failed") else payload.get("status")
        if (
            payload.get("running")
            or payload.get("isolation_cleanup_pending")
            or status not in TERMINAL_STATUSES
            or _run_execution_may_be_active(task_id, record.owner_token, payload)
        ):
            raise CodexRequestError("任务仍在运行或停止中，请先取消并等待停止后再删除", 409)
        # A separate tombstone survives late metadata writes and stale resume
        # attempts. Artifacts, installed strategies and cache tasks remain intact.
        connection.execute("INSERT INTO codex_deleted_runs VALUES (?, ?)", (task_id, time.time()))
        unlink_run_from_conversations(connection, task_id)
    return {"deleted": True, "task_id": task_id}
