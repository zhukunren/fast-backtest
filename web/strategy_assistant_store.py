"""Owner-bound durable conversations and atomic task-lease checked updates."""

from __future__ import annotations

import json
import re
import time
from contextlib import closing

from web.codex_service import Cancelled, CodexRequestError
from web.task_coordinator import TaskOwnershipError, create_web_progress_state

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


def mutate(cid, owner, strategy, transform, *, lease=None, terminal=False):
    with closing(connection()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if lease is not None:
            row = conn.execute("SELECT * FROM web_task_state WHERE state_key=?", (lease._state._state_key,)).fetchone()
            if (
                row is None
                or row["owner_token"] != lease._owner_token
                or row["task_id"] != lease.task_id
                or not json.loads(row["payload_json"]).get("running")
            ):
                raise TaskOwnershipError("analysis task ownership lost")
            if not terminal and json.loads(row["payload_json"]).get("cancellation_requested"):
                raise Cancelled("分析已停止")
        payload = read(conn, cid, owner, strategy)
        transform(payload)
        write(conn, payload, owner, strategy)
        conn.commit()
        return payload


def get(cid, owner, strategy):
    with closing(connection()) as conn:
        payload = read(conn, cid, owner, strategy)
    job = payload.get("active_job")
    if job and not state(job).snapshot().get("running"):

        def interrupted(value):
            if value.get("active_job") == job:
                value.pop("active_job", None)
                value["messages"][-1].update(status="error", error="分析已中断，请重新发送问题", activity="")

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
        task = state(job)
        with closing(task.task_store._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM web_task_state WHERE state_key=?", (task._state_key,)).fetchone()
            if row:
                value = task.task_store._row_payload(row)
                if value.get("running"):
                    value["cancellation_requested"] = True
                    task.task_store._write_row(
                        conn,
                        state_key=row["state_key"],
                        exclusive_group=row["exclusive_group"],
                        current_key=row["current_key"],
                        owner_token=row["owner_token"],
                        task_id=row["task_id"],
                        payload=value,
                        updated_at=time.time(),
                    )
            conn.commit()
    return public(get(cid, owner, strategy))
