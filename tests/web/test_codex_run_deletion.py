from __future__ import annotations

import json
import os
import socket
import threading
import time
from types import SimpleNamespace

import pytest

import web.domains.codex.service as service
import web.domains.codex.sessions.conversation_store as conversation_store
import web.domains.codex.sessions.conversations as conversations
from web.tasks.progress import SharedProgressState, TaskOwnershipError
from web.tasks.store import SQLiteTaskStore

TASK = "codex-" + "a" * 32


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setattr(service.runs, "paths", lambda task_id: (tmp_path / "strategy.py", tmp_path / "run"))
    return tmp_path


def terminal_run(task_id=TASK, status="unmet", **values):
    state = service.runs.run_state(task_id)
    lease = state.start_task(total=2, task_id=task_id)
    assert lease is not None
    lease.update_metadata(request={"requirement": "动量策略", "iterations": 2}, **values)
    service.runs.finish(lease, status)
    return state, lease


@pytest.mark.parametrize("status", sorted(service.runs.TERMINAL_STATUSES))
def test_delete_terminal_record_is_durable_and_keeps_artifacts(isolated, status):
    state, lease = terminal_run(status=status, installed_strategy="installed_strategy")
    source = isolated / "strategy.py"
    source.write_text("source")
    artifact = isolated / "run" / "candidate.py"
    artifact.parent.mkdir()
    artifact.write_text("candidate")
    cache = isolated / "cache.json"
    cache.write_text("cache")

    assert service.delete_run(TASK) == {"deleted": True, "task_id": TASK}
    assert service.list_runs() == []
    for action in (
        service.get_run,
        service.source_for_run,
        service.config_for_run,
        service.cancel_run,
        service.install_run,
        service.resume_run,
        service.delete_run,
    ):
        with pytest.raises(service.CodexRequestError) as caught:
            action(TASK)
        assert caught.value.status_code == 404
    assert source.read_text() == "source"
    assert artifact.read_text() == "candidate"
    assert cache.read_text() == "cache"
    assert state._store.read(state._state_key)["installed_strategy"] == "installed_strategy"

    # A stale heartbeat is rejected; a late terminal metadata write cannot
    # recreate a visible record because deletion lives in a separate table.
    with pytest.raises(TaskOwnershipError):
        lease.checkpoint()
    state.update_task(task_id=TASK, transform=lambda payload: payload.update(installed_strategy="late_install"))
    assert service.list_runs() == []
    with pytest.raises(service.CodexRequestError) as caught:
        service.get_run(TASK)
    assert caught.value.status_code == 404


def test_delete_requires_actual_stop_after_cancellation(isolated):
    lease = service.runs.run_state(TASK).start_task(total=2, task_id=TASK)
    assert lease is not None
    lease.update_metadata(status="generating")
    try:
        for cancelling in (False, True):
            if cancelling:
                service.cancel_run(TASK)
            with pytest.raises(service.CodexRequestError) as caught:
                service.delete_run(TASK)
            assert caught.value.status_code == 409
            assert service.get_run(TASK)["running"] is True
        service.runs.finish(lease, "qualified")
        assert service.get_run(TASK)["status"] == "cancelled"
        assert service.delete_run(TASK)["deleted"] is True
    finally:
        lease.stop_heartbeat()


def test_delete_rejects_terminal_lease_while_execution_thread_still_alive(isolated):
    terminal_run(status="failed")
    release = threading.Event()
    worker = threading.Thread(target=lambda: release.wait(3), name=TASK)
    worker.start()
    try:
        with pytest.raises(service.CodexRequestError) as caught:
            service.delete_run(TASK)
        assert caught.value.status_code == 409
    finally:
        release.set()
        worker.join(3)
    assert service.delete_run(TASK)["deleted"] is True


def test_delete_rejects_expired_lease_with_live_owner_in_another_process(isolated, monkeypatch):
    import psutil

    state, _ = terminal_run(status="failed")
    state.update_task(task_id=TASK, transform=lambda payload: payload.update(error="task owner lease expired"))
    other_pid = os.getpid() + 100000
    with state._store._connect() as connection:
        connection.execute(
            "UPDATE web_task_state SET owner_token = ? WHERE state_key = ?",
            (f"{socket.gethostname()}:{other_pid}:owner", state._state_key),
        )
    monkeypatch.setattr(psutil, "pid_exists", lambda pid: pid == other_pid)
    with pytest.raises(service.CodexRequestError) as caught:
        service.delete_run(TASK)
    assert caught.value.status_code == 409
    monkeypatch.setattr(psutil, "pid_exists", lambda pid: False)
    assert service.delete_run(TASK)["deleted"] is True


def test_list_limit_is_applied_after_deletion_filter(isolated, monkeypatch):
    survivor = "codex-" + "1" * 32
    state, _ = terminal_run(survivor)
    for index in range(35):
        task_id = "codex-" + f"{index + 100:032x}"
        terminal_run(task_id)
        service.delete_run(task_id)

    opened_connections = []
    statements = []
    original_connect = SQLiteTaskStore._connect

    def traced_connect(store):
        connection = original_connect(store)
        opened_connections.append(connection)
        connection.set_trace_callback(statements.append)
        return connection

    with monkeypatch.context() as patch:
        patch.setattr(SQLiteTaskStore, "_connect", traced_connect)
        assert [run["task_id"] for run in service.list_runs()] == [survivor]
    assert len(opened_connections) == 1
    selects = [statement for statement in statements if statement.startswith("SELECT")]
    assert len(selects) == 1
    with state.task_store.connection() as connection:
        plan = [row["detail"] for row in connection.execute("EXPLAIN QUERY PLAN " + selects[0])]
    assert any("codex_run_history_recent_idx" in step for step in plan)
    assert all("TEMP B-TREE" not in step for step in plan)


def test_history_still_reconciles_expired_run_leases(isolated):
    state = service.runs.run_state(TASK)
    lease = state.start_task(total=1, task_id=TASK)
    assert lease is not None
    lease.update_metadata(status="generating")
    lease.stop_heartbeat()
    store = state.task_store
    with store.connection(write=True) as connection:
        record = store.read_record(connection, state_key=state._state_key, task_id=TASK)
        assert record is not None
        record.payload["updated_at"] = time.time() - store.lease_timeout_sec - 1.0
        store.write_record(connection, record)

    (run,) = service.list_runs()
    assert run["status"] == "failed"
    assert run["error"] == "task owner lease expired"
    with store.connection() as connection:
        record = store.read_record(connection, state_key=state._state_key, task_id=TASK)
    assert record is not None and record.payload["running"] is False and record.payload["failed"] is True


def test_delete_unlinks_run_without_deleting_conversation_or_user_messages(isolated):
    terminal_run()
    conversation = conversations.create_conversation({"task_id": TASK})
    assert conversation["run_ids"] == [TASK]
    service.delete_run(TASK)
    saved = conversations.get_conversation(conversation["id"])
    assert saved["run_ids"] == []
    assert [message["text"] for message in saved["messages"]] == ["动量策略"]
    assert all("task_id" not in message for message in saved["messages"])
    assert "真实任务上下文：{}" in conversations._prompt(saved)
    assert "动量策略" in conversations._prompt(saved)


def test_delete_backfills_legacy_links_once_and_reads_only_associated_dialogue(isolated, monkeypatch):
    state, _ = terminal_run()
    later_run = "codex-" + "b" * 32
    terminal_run(later_run)
    first_id = "conversation-" + "1" * 32
    second_id = "conversation-" + "2" * 32
    unrelated_id = "conversation-" + "3" * 32
    assert conversations.list_conversations() == []
    with state.task_store.connection(write=True) as connection:
        for conversation_id, run_ids in ((first_id, [TASK, later_run]), (second_id, [TASK]), (unrelated_id, [])):
            payload = {
                "id": conversation_id,
                "title": "旧对话",
                "messages": [{"role": "run", "task_id": run_id} for run_id in run_ids],
                "run_ids": run_ids,
                "updated_at": 1.0,
            }
            connection.execute(
                "INSERT INTO codex_conversations VALUES (?, ?, ?)", (conversation_id, json.dumps(payload), 1.0)
            )

    service.delete_run(TASK)
    assert conversations.get_conversation(first_id)["run_ids"] == [later_run]
    assert conversations.get_conversation(second_id)["run_ids"] == []
    assert conversations.get_conversation(unrelated_id)["updated_at"] == 1.0

    decoded_ids = []

    def track_loads(value):
        payload = json.loads(value)
        decoded_ids.append(payload["id"])
        return payload

    monkeypatch.setattr(conversation_store, "json", SimpleNamespace(loads=track_loads, dumps=json.dumps))
    service.delete_run(later_run)
    assert decoded_ids == [first_id]
    assert conversations.get_conversation(first_id)["messages"] == []
    assert conversations.get_conversation(unrelated_id)["updated_at"] == 1.0


def test_bound_run_is_found_by_index_and_cannot_be_relinked_after_delete(isolated):
    terminal_run()
    conversation_id = conversations.create_conversation()["id"]
    request = {"requirement": "动量策略"}
    conversations.bind_run(conversation_id, TASK, request)

    service.delete_run(TASK)
    assert conversations.get_conversation(conversation_id)["run_ids"] == []
    with pytest.raises(service.CodexRequestError) as caught:
        conversations.bind_run(conversation_id, TASK, request)
    assert caught.value.status_code == 404
    assert [m["text"] for m in conversations.get_conversation(conversation_id)["messages"]] == ["动量策略"]


def test_delete_winning_resume_race_prevents_worker_start_and_releases_new_lease(isolated, monkeypatch):
    state, _ = terminal_run(status="failed", execution_mode="project_agent", thread_id="saved-thread")
    control = isolated / "run/workspace/.codex-task/task.json"
    control.parent.mkdir(parents=True)
    control.write_text("{}")
    original_start = SharedProgressState.start_task
    started_workers = []

    def race_start(self, **kwargs):
        service.delete_run(TASK)
        return original_start(self, **kwargs)

    monkeypatch.setattr(SharedProgressState, "start_task", race_start)
    monkeypatch.setattr(service, "execute_run", lambda *args, **kwargs: started_workers.append(args))
    with pytest.raises(service.CodexRequestError) as caught:
        service.resume_run(TASK)
    assert caught.value.status_code == 404
    assert started_workers == []
    assert state._store.read(state._state_key)["running"] is False
    assert service.list_runs() == []


def test_resume_winning_delete_race_keeps_record_and_rejects_deletion(isolated, monkeypatch):
    terminal_run(status="failed", execution_mode="project_agent", thread_id="saved-thread")
    control = isolated / "run/workspace/.codex-task/task.json"
    control.parent.mkdir(parents=True)
    control.write_text("{}")
    original_start = SharedProgressState.start_task
    admitted = []

    def race_start(self, **kwargs):
        lease = original_start(self, **kwargs)
        admitted.append(lease)
        with pytest.raises(service.CodexRequestError) as caught:
            service.delete_run(TASK)
        assert caught.value.status_code == 409
        return lease

    class Worker:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr(SharedProgressState, "start_task", race_start)
    monkeypatch.setattr(service, "threading", SimpleNamespace(Thread=Worker, enumerate=threading.enumerate))
    try:
        resumed = service.resume_run(TASK)
        assert resumed["running"] is True
        assert [run["task_id"] for run in service.list_runs()] == [TASK]
    finally:
        service.runs.finish(admitted[0], "cancelled")


def test_create_conversation_cannot_relink_deleted_snapshot(isolated, monkeypatch):
    terminal_run()
    original_get = service.get_run

    def delete_after_snapshot(task_id):
        saved = original_get(task_id)
        service.delete_run(task_id)
        return saved

    monkeypatch.setattr(service.runs, "get_run", delete_after_snapshot)
    with pytest.raises(service.CodexRequestError) as caught:
        conversations.create_conversation({"task_id": TASK})
    assert caught.value.status_code == 404
    assert conversations.list_conversations() == []


def test_creating_conversation_rolls_back_both_records_on_write_failure(isolated, monkeypatch):
    terminal_run()
    write = conversations._write

    def fail_after_write(connection, payload):
        write(connection, payload)
        raise RuntimeError("conversation write interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(conversations, "_write", fail_after_write)
        with pytest.raises(RuntimeError, match="conversation write interrupted"):
            conversations.create_conversation({"task_id": TASK})
    assert not service.get_run(TASK).get("conversation_id")
    assert conversations.list_conversations() == []

    linked = conversations.create_conversation({"task_id": TASK})
    assert service.get_run(TASK)["conversation_id"] == linked["id"]
    assert conversations.create_conversation({"task_id": TASK}) == linked


def test_list_runs_excludes_deleted_records_before_limiting(isolated):
    terminal_run()
    for index in range(30):
        deleted_id = f"codex-{index:032x}"
        terminal_run(task_id=deleted_id)
        service.delete_run(deleted_id)
    assert [run["task_id"] for run in service.list_runs()] == [TASK]


@pytest.mark.parametrize("task_id", ["bad-id", "codex-" + "0" * 32])
def test_delete_missing_record_returns_not_found(isolated, task_id):
    with pytest.raises(service.CodexRequestError) as caught:
        service.delete_run(task_id)
    assert caught.value.status_code == 404
