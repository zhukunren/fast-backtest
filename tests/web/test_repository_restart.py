from __future__ import annotations

import os
import signal

import pytest
from flask import Flask

from web import server_restart
from web.operations import common as maintenance_common
from web.operations import repository as repository_update
from web.tasks.coordinator import TaskOwnershipError, create_web_progress_state

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def reset_restart_state(tmp_path, monkeypatch):
    state = create_web_progress_state(
        state_key="maintenance",
        current_key="current",
        include_error=True,
        environ={"WEB_TASK_STATE_DB": str(tmp_path / "maintenance.sqlite3")},
    )
    monkeypatch.setattr(maintenance_common, "MAINTENANCE_PROGRESS", state)
    monkeypatch.setattr(repository_update, "MAINTENANCE_PROGRESS", state)
    server_restart._PENDING.clear()
    yield
    server_restart._PENDING.clear()


@pytest.fixture
def restart_runtime(monkeypatch):
    callbacks, signals = [], []

    class Timer:
        def __init__(self, delay, callback):
            assert delay == 3
            callbacks.append(callback)

        def start(self):
            pass

        def cancel(self):
            pass

    monkeypatch.setattr(server_restart, "Timer", Timer)
    monkeypatch.setattr(server_restart, "automatic_restart_enabled", lambda: True)
    monkeypatch.setattr(server_restart, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(server_restart.os, "kill", lambda pid, sig: signals.append((pid, sig)))
    return callbacks, signals


@pytest.mark.parametrize("opt_in,invocation,exec_pid", [("", "id", "self"), ("1", "", "self"), ("1", "id", "other")])
def test_restart_requires_opt_in_and_direct_systemd_supervision(monkeypatch, opt_in, invocation, exec_pid):
    monkeypatch.setenv("WEB_GITHUB_UPDATE_AUTO_RESTART", opt_in)
    monkeypatch.setenv("INVOCATION_ID", invocation)
    monkeypatch.setenv("SYSTEMD_EXEC_PID", str(os.getpid()) if exec_pid == "self" else "0")
    assert not server_restart.automatic_restart_enabled()
    assert server_restart.prepare_restart() is None


def test_direct_systemd_process_is_supported_on_posix(monkeypatch):
    monkeypatch.setenv("WEB_GITHUB_UPDATE_AUTO_RESTART", "1")
    monkeypatch.setenv("INVOCATION_ID", "a" * 32)
    monkeypatch.setenv("SYSTEMD_EXEC_PID", str(os.getpid()))
    assert server_restart.automatic_restart_enabled() is (os.name == "posix")


def test_restart_requires_completion_and_rejects_new_mutations(restart_runtime):
    callbacks, signals = restart_runtime
    app = Flask(__name__)
    app.before_request(server_restart.reject_during_restart)
    app.add_url_rule("/task", view_func=lambda: {"ok": True}, methods=["GET", "POST"])
    ticket = server_restart.prepare_restart()
    assert ticket is not None
    with app.test_client() as client:
        assert client.get("/task").status_code == 200
        blocked = client.post("/task")
        assert blocked.status_code == 503 and blocked.headers["Retry-After"] == "3"
        assert blocked.json["error"] == "server_restarting"
    assert not signals
    ticket.complete()
    callbacks[0]()
    assert signals == [(os.getpid(), signal.SIGTERM)]
    assert server_restart._PENDING.is_set()


def test_cancelled_restart_does_not_signal_and_reopens_submissions(restart_runtime):
    callbacks, signals = restart_runtime
    ticket = server_restart.prepare_restart()
    with pytest.raises(server_restart.RestartScheduleError, match="已经安排"):
        server_restart.prepare_restart()
    ticket.cancel()
    callbacks[0]()
    assert not signals and not server_restart._PENDING.is_set()


def test_cancelled_callback_cannot_unlock_a_later_restart(restart_runtime):
    callbacks, signals = restart_runtime
    previous = server_restart.prepare_restart()
    previous.cancel()
    current = server_restart.prepare_restart()
    callbacks[0]()
    assert not signals and server_restart._PENDING.is_set()
    current.complete()
    callbacks[1]()
    assert signals == [(os.getpid(), signal.SIGTERM)]


def test_composed_server_blocks_mutations_but_keeps_read_authentication(monkeypatch):
    from web.server import create_app

    monkeypatch.setenv("WEB_ADMIN_TOKEN", "test-admin-token")
    server_restart._PENDING.set()
    with create_app().test_client() as client:
        assert client.post("/api/admin/version-update/run").status_code == 503
        assert client.post("/api/codex/runs").status_code == 503
        assert client.get("/api/admin/status").status_code == 401


def test_restart_barrier_blocks_task_admission_after_http_checks_have_already_passed():
    server_restart._PENDING.set()
    assert maintenance_common.start_maintenance_task(total=1) is None
    server_restart._PENDING.clear()
    lease = maintenance_common.start_maintenance_task(total=1)
    assert lease is not None
    lease.cancel()


def test_restart_deadline_does_not_terminate_an_unfinished_update(restart_runtime, monkeypatch):
    callbacks, signals = restart_runtime
    ticket = server_restart.prepare_restart()
    monkeypatch.setattr(ticket._ready, "wait", lambda **kwargs: False)
    callbacks[0]()
    assert not signals and not server_restart._PENDING.is_set()


def test_scheduling_failure_does_not_block_the_server(restart_runtime, monkeypatch):
    def fail(_self):
        raise RuntimeError("thread unavailable")

    monkeypatch.setattr(server_restart.Timer, "start", fail)
    with pytest.raises(server_restart.RestartScheduleError, match="手动重启"):
        server_restart.prepare_restart()
    assert not server_restart._PENDING.is_set()


def test_signal_failure_reopens_submissions(restart_runtime, monkeypatch):
    callbacks, _ = restart_runtime
    monkeypatch.setattr(server_restart.os, "kill", lambda *args: (_ for _ in ()).throw(OSError("denied")))
    ticket = server_restart.prepare_restart()
    ticket.complete()
    callbacks[0]()
    assert not server_restart._PENDING.is_set()


@pytest.mark.parametrize(
    "case",
    [
        "updated",
        "unchanged",
        "fetch_failed",
        "merge_failed",
        "lost_lease",
        "schedule_failed",
        "finish_failed",
        "finish_cancelled",
        "replaced_after_finish",
    ],
)
def test_update_restarts_only_after_its_own_successful_result_is_persisted(monkeypatch, case):
    events = []
    replacement_leases = []
    preflight = {
        "branch": "main",
        "update_branch": "main",
        "revision": "a" * 40,
        "ahead": 0,
        "behind": 0 if case == "unchanged" else 2,
    }

    class ImmediateThread:
        def __init__(self, *, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    class Ticket:
        def complete(self):
            progress = maintenance_common.get_maintenance_progress()
            assert not progress["running"] and progress["results"][-1]["restart_scheduled"]
            events.append("restart")

        def cancel(self):
            events.append("cancel")

    def prepare():
        events.append("prepare")
        if case == "schedule_failed":
            raise server_restart.RestartScheduleError("restart unavailable")
        return Ticket()

    def run(task, **kwargs):
        failed = (case == "fetch_failed" and task.kind == "git_fetch") or (
            case == "merge_failed" and task.kind == "git_fast_forward"
        )
        return {"task": task.kind, "status": "failed" if failed else "completed"}

    def checkpoint(lease):
        if case == "lost_lease" and "prepare" in events:
            raise TaskOwnershipError("cancelled after merge")

    def finish(*args, **kwargs):
        if case == "finish_cancelled":
            kwargs["task_lease"].update_metadata(cancellation_requested=True)
        completed = maintenance_common.finish_task(*args, **kwargs)
        if case == "replaced_after_finish":
            replacement_leases.append(maintenance_common.start_maintenance_task(total=1))
        events.append("persisted")
        return completed and case != "finish_failed"

    monkeypatch.setattr(repository_update.threading, "Thread", ImmediateThread)
    monkeypatch.setattr(repository_update, "_validate_version_preflight", lambda: dict(preflight))
    monkeypatch.setattr(repository_update, "_git_text", lambda *args, **kwargs: "b" * 40)
    monkeypatch.setattr(repository_update, "run_command", run)
    monkeypatch.setattr(repository_update, "prepare_restart", prepare)
    monkeypatch.setattr(repository_update, "checkpoint_task", checkpoint)
    monkeypatch.setattr(repository_update, "finish_task", finish)
    try:
        assert repository_update.start_version_update()
        assert ("restart" in events) is (case == "updated")
        if case == "updated":
            assert events == ["prepare", "persisted", "restart"]
        if case in {"lost_lease", "finish_failed", "finish_cancelled", "replaced_after_finish"}:
            assert events[-1] == "cancel"
    finally:
        for lease in replacement_leases:
            if lease is not None:
                lease.cancel()
