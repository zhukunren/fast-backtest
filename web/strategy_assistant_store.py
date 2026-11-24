"""Owner-bound durable conversations and atomic task-lease checked updates."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from contextlib import closing, contextmanager
from typing import Literal

from web.codex_service import Cancelled, CodexRequestError
from web.task_coordinator import TaskOwnershipError, create_web_progress_state
from web.task_lease import TaskLease

ID = re.compile(r"^assistant-[0-9a-f]{32}$")


def state(job: str):
    return create_web_progress_state(state_key="strategy-assistant:" + job, current_key="current", include_error=True)


def connection():
    conn = state("store").task_store._connect()
    conn.execute(
        "CREATE TABLE IF NOT EXISTS strategy_assistant_conversations "
        "(id TEXT PRIMARY KEY, owner TEXT NOT NULL, strategy TEXT NOT NULL, payload TEXT NOT NULL, updated REAL NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS assistant_owner ON strategy_assistant_conversations(owner, strategy, updated)"
    )
    return conn


def read(conn, cid: str, owner: str, strategy: str) -> dict:
    if not isinstance(cid, str) or not ID.fullmatch(cid):
        raise CodexRequestError("对话不存在", 404)
    row = conn.execute(
        "SELECT payload FROM strategy_assistant_conversations WHERE id=? AND owner=? AND strategy=?",
        (cid, owner, strategy),
    ).fetchone()
    if row is None:
        raise CodexRequestError("对话不存在", 404)
    return json.loads(row["payload"])


def write(conn, payload, owner, strategy):
    payload["updated_at"] = time.time()
    conn.execute(
        "INSERT INTO strategy_assistant_conversations VALUES (?,?,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload, updated=excluded.updated",
        (payload["id"], owner, strategy, json.dumps(payload, ensure_ascii=True), payload["updated_at"]),
    )


@contextmanager
def _write_transaction(*, lease: TaskLease | None = None, allow_cancelled: bool = False):
    with closing(connection()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if lease is not None:
            row = conn.execute("SELECT * FROM web_task_state WHERE state_key=?", (lease._state._state_key,)).fetchone()
            if row is None or row["owner_token"] != lease._owner_token or row["task_id"] != lease.task_id:
                raise TaskOwnershipError("analysis task ownership lost")
            progress = json.loads(row["payload_json"])
            if not progress.get("running"):
                raise TaskOwnershipError("analysis task ownership lost")
            if not allow_cancelled and progress.get("cancellation_requested"):
                raise Cancelled("分析已停止")
        yield conn
        conn.commit()


def mutate(cid, owner, strategy, transform, *, lease=None, allow_cancelled=False):
    with _write_transaction(lease=lease, allow_cancelled=allow_cancelled) as conn:
        payload = read(conn, cid, owner, strategy)
        transform(payload)
        write(conn, payload, owner, strategy)
        return payload


def request_already_submitted(payload: dict, request_id: str, *, question: str) -> bool:
    for message in payload["messages"]:
        if message.get("request_id") == request_id and message["role"] == "user":
            if message["text"] != question:
                raise CodexRequestError("同一请求编号不能发送不同问题", 409)
            return True
    return False


def reserve_turn(
    cid: str,
    owner: str,
    strategy: str,
    prepare: Callable[[dict], None],
    *,
    lease: TaskLease,
    request_id: str,
    question: str,
) -> tuple[dict, bool]:
    """Reserve one turn after checking its request ID in the write transaction."""
    with _write_transaction(lease=lease) as conn:
        payload = read(conn, cid, owner, strategy)
        if request_already_submitted(payload, request_id, question=question):
            return payload, False
        if payload.get("active_job"):
            raise CodexRequestError("请等待本轮分析结束", 409)
        prepare(payload)
        payload["active_job"] = lease.task_id
        write(conn, payload, owner, strategy)
        return payload, True


def _finish_reply(payload: dict, *, status: str, **fields: object) -> None:
    payload["messages"][-1].update(fields, status=status, activity="")
    payload.pop("active_job", None)


def _require_active_turn(payload: dict, lease: TaskLease) -> None:
    if payload.get("active_job") != lease.task_id:
        raise TaskOwnershipError("analysis reply ownership lost")


def _mutate_active_turn(
    cid: str,
    owner: str,
    strategy: str,
    transform: Callable[[dict], None],
    *,
    lease: TaskLease,
    allow_cancelled: bool = False,
) -> None:
    def owned_transform(payload: dict) -> None:
        _require_active_turn(payload, lease)
        transform(payload)

    mutate(cid, owner, strategy, owned_transform, lease=lease, allow_cancelled=allow_cancelled)


def read_active_turn(cid: str, owner: str, strategy: str, *, lease: TaskLease) -> dict:
    """Read the turn currently owned by a background worker."""
    with closing(connection()) as conn:
        payload = read(conn, cid, owner, strategy)
    _require_active_turn(payload, lease)
    return payload


def record_model_session(
    cid: str, owner: str, strategy: str, *, lease: TaskLease, thread_id: str, runtime_version: str
) -> None:
    _mutate_active_turn(
        cid,
        owner,
        strategy,
        lambda payload: payload.update(thread_id=thread_id, runtime_version=runtime_version),
        lease=lease,
    )


def record_diagnostic(cid: str, owner: str, strategy: str, *, lease: TaskLease, request_id: str, summary: dict) -> dict:
    recorded = {**summary, "request_id": request_id}

    def change(payload: dict) -> None:
        payload["processed_requests"].append(request_id)
        payload["messages"][-1]["artifacts"].append(recorded)

    _mutate_active_turn(cid, owner, strategy, change, lease=lease)
    return recorded


def recorded_diagnostic_ids(payload: dict) -> set[str]:
    """Return diagnostics published on a reply. The processed list also tracks skipped requests."""
    return {
        artifact["request_id"]
        for message in payload.get("messages", ())
        for artifact in message.get("artifacts", ())
        if artifact.get("kind") == "diagnostic_backtest" and isinstance(artifact.get("request_id"), str)
    }


def update_reply(
    cid: str,
    owner: str,
    strategy: str,
    *,
    lease: TaskLease,
    status: Literal["complete", "cancelled", "error"] | None = None,
    **fields: object,
) -> None:
    """Write the current worker's reply and its terminal state transactionally."""

    def change(payload: dict) -> None:
        if status is None:
            payload["messages"][-1].update(fields)
        else:
            _finish_reply(payload, status=status, **fields)

    _mutate_active_turn(cid, owner, strategy, change, lease=lease, allow_cancelled=status in ("cancelled", "error"))


def get(cid, owner, strategy):
    with closing(connection()) as conn:
        payload = read(conn, cid, owner, strategy)
    job = payload.get("active_job")
    if job and not state(job).snapshot().get("running"):

        def interrupted(value):
            if value.get("active_job") == job:
                _finish_reply(value, status="error", error="分析已中断，请重新发送问题")

        return mutate(cid, owner, strategy, interrupted)
    return payload


def list_conversations(owner, strategy):
    with closing(connection()) as conn:
        rows = conn.execute(
            "SELECT id FROM strategy_assistant_conversations WHERE owner=? AND strategy=? ORDER BY updated DESC,id LIMIT 30",
            (owner, strategy),
        ).fetchall()
    return [public(get(row["id"], owner, strategy), brief=True) for row in rows]


def public(payload, *, brief=False):
    keys = (
        ("id", "title", "scope", "updated_at", "active_job")
        if brief
        else ("id", "title", "scope", "updated_at", "active_job", "messages")
    )
    return {key: payload[key] for key in keys if key in payload}


def cancel(cid, owner, strategy):
    payload = get(cid, owner, strategy)
    job = payload.get("active_job")
    if job:
        state(job).request_cancel(task_id=job, authorize=None)
    return public(get(cid, owner, strategy))
