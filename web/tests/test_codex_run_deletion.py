from __future__ import annotations

import os
import socket
import threading
from types import SimpleNamespace

import pytest

import web.codex_conversations as conversations
import web.codex_service as service
from web.task_coordinator import SharedProgressState, TaskOwnershipError

TASK = "codex-" + "a" * 32


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setattr(service, "_paths", lambda task_id: (tmp_path / "strategy.py", tmp_path / "run"))
    return tmp_path


def terminal_run(task_id=TASK, status="unmet", **values):
    state = service._state(task_id)
    lease = state.start_task(total=2, task_id=task_id)
    assert lease is not None
    lease.update_metadata(request={"requirement": "动量策略", "iterations": 2}, **values)
    service._finish(lease, status)
    return state, lease


@pytest.mark.parametrize("status", sorted(service.TERMINAL_STATUSES))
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
    state.update_metadata(installed_strategy="late_install")
    assert service.list_runs() == []
    with pytest.raises(service.CodexRequestError) as caught:
        service.get_run(TASK)
    assert caught.value.status_code == 404


def test_delete_requires_actual_stop_after_cancellation(isolated):
    lease = service._state(TASK).start_task(total=2, task_id=TASK)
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
        service._finish(lease, "qualified")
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
    state.update_metadata(error="task owner lease expired")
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


def test_list_limit_is_applied_after_deletion_filter(isolated):
    survivor = "codex-" + "1" * 32
    terminal_run(survivor)
    for index in range(35):
        task_id = "codex-" + f"{index + 100:032x}"
        terminal_run(task_id)
        service.delete_run(task_id)
    assert [run["task_id"] for run in service.list_runs()] == [survivor]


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
        service._finish(admitted[0], "cancelled")


def test_create_conversation_cannot_relink_deleted_snapshot(isolated, monkeypatch):
    terminal_run()
    original_get = service.get_run

    def delete_after_snapshot(task_id):
        saved = original_get(task_id)
        service.delete_run(task_id)
        return saved

    monkeypatch.setattr(service, "get_run", delete_after_snapshot)
    with pytest.raises(service.CodexRequestError) as caught:
        conversations.create_conversation({"task_id": TASK})
    assert caught.value.status_code == 404
    assert conversations.list_conversations() == []


@pytest.mark.parametrize("task_id", ["bad-id", "codex-" + "0" * 32])
def test_delete_missing_record_returns_not_found(isolated, task_id):
    with pytest.raises(service.CodexRequestError) as caught:
        service.delete_run(task_id)
    assert caught.value.status_code == 404
