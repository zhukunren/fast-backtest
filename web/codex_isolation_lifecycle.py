"""Persisted ownership prevents forgotten Docker units after control-plane loss."""

import time
from contextlib import closing

from strategies.isolation.client import IsolationExecutionError, remove_owned_container


def reconcile_pending_sandboxes(store, prefix: str) -> int:
    with closing(store._connect()) as connection:
        rows = connection.execute(
            "SELECT state_key, task_id, owner_token FROM web_task_state WHERE state_key LIKE ? "
            "AND json_extract(payload_json, '$.isolation_cleanup_pending') = 1 ORDER BY state_key",
            (prefix + "%",),
        ).fetchall()
    recovered = 0
    for row in rows:
        payload = store.read(row["state_key"])
        if payload is None or payload.get("running"):
            raise IsolationExecutionError("sandbox_cleanup_pending")
        names = payload.get("active_sandbox_names") or [payload.get("active_sandbox_name")]
        if type(names) is not list or not names or not all(isinstance(name, str) for name in names):
            raise IsolationExecutionError("sandbox_cleanup_unconfirmed")
        for name in names:
            if not remove_owned_container("docker", name):
                raise IsolationExecutionError("sandbox_cleanup_unconfirmed")
        with closing(store._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM web_task_state WHERE state_key = ?", (row["state_key"],)
            ).fetchone()
            if current is None or current["owner_token"] != row["owner_token"]:
                raise IsolationExecutionError("sandbox_owner_changed")
            current_payload = store._row_payload(current)
            current_names = current_payload.get("active_sandbox_names") or [current_payload.get("active_sandbox_name")]
            if current_payload.get("running") or current_names != names:
                raise IsolationExecutionError("sandbox_owner_changed")
            current_payload.update(isolation_cleanup_pending=False, active_sandbox_name=None, active_sandbox_names=[])
            store._write_row(
                connection,
                state_key=current["state_key"],
                exclusive_group=current["exclusive_group"],
                current_key=current["current_key"],
                owner_token=current["owner_token"],
                task_id=current["task_id"],
                payload=current_payload,
                updated_at=time.time(),
            )
            connection.commit()
        recovered += 1
    return recovered
