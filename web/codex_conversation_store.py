"""Conversation payloads and their indexed run associations in the task database."""

from __future__ import annotations

import json
import time
from sqlite3 import Connection
from typing import Any


def _run_ids(payload: dict[str, Any]) -> set[str]:
    return {run_id for run_id in payload.get("run_ids", ()) if isinstance(run_id, str)}


def ensure_conversation_schema(connection: Connection, *, write: bool) -> None:
    """Backfill existing run links once, inside the caller's write transaction."""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS codex_conversations "
        "(id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL NOT NULL)"
    )
    if (
        not write
        or connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'codex_conversation_runs'"
        ).fetchone()
    ):
        return
    connection.execute(
        "CREATE TABLE codex_conversation_runs "
        "(run_id TEXT NOT NULL, conversation_id TEXT NOT NULL, "
        "PRIMARY KEY (run_id, conversation_id)) WITHOUT ROWID"
    )
    connection.execute(
        "CREATE INDEX codex_conversation_runs_by_conversation ON codex_conversation_runs (conversation_id)"
    )
    rows = connection.execute("SELECT id, payload FROM codex_conversations ORDER BY id")
    connection.executemany(
        "INSERT INTO codex_conversation_runs (run_id, conversation_id) VALUES (?, ?)",
        ((run_id, row["id"]) for row in rows for run_id in sorted(_run_ids(json.loads(row["payload"])))),
    )


def write_conversation(connection: Connection, payload: dict[str, Any]) -> None:
    """Write the dialogue and update its lookup entries in the same transaction."""
    conversation_id = payload["id"]
    payload["updated_at"] = time.time()
    connection.execute(
        "INSERT OR REPLACE INTO codex_conversations VALUES (?, ?, ?)",
        (conversation_id, json.dumps(payload, ensure_ascii=True), payload["updated_at"]),
    )
    previous_ids = {
        row["run_id"]
        for row in connection.execute(
            "SELECT run_id FROM codex_conversation_runs WHERE conversation_id = ?", (conversation_id,)
        )
    }
    current_ids = _run_ids(payload)
    removed = previous_ids - current_ids
    added = current_ids - previous_ids
    if removed:
        connection.executemany(
            "DELETE FROM codex_conversation_runs WHERE run_id = ? AND conversation_id = ?",
            ((run_id, conversation_id) for run_id in sorted(removed)),
        )
    if added:
        connection.executemany(
            "INSERT INTO codex_conversation_runs (run_id, conversation_id) VALUES (?, ?)",
            ((run_id, conversation_id) for run_id in sorted(added)),
        )


def unlink_run_from_conversations(connection: Connection, task_id: str) -> None:
    ensure_conversation_schema(connection, write=True)
    rows = connection.execute(
        "SELECT conversation.payload FROM codex_conversation_runs AS link "
        "JOIN codex_conversations AS conversation ON conversation.id = link.conversation_id "
        "WHERE link.run_id = ? ORDER BY link.conversation_id",
        (task_id,),
    ).fetchall()
    for row in rows:
        conversation = json.loads(row["payload"])
        conversation["run_ids"] = [run_id for run_id in conversation["run_ids"] if run_id != task_id]
        conversation["messages"] = [
            item
            for item in conversation["messages"]
            if not (item.get("task_id") == task_id and item.get("role") == "run")
        ]
        for item in conversation["messages"]:
            if item.get("task_id") == task_id:
                item.pop("task_id")
        write_conversation(connection, conversation)
