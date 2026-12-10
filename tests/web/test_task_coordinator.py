from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask

from web.http import admin as admin_routes
from web.operations import common as maintenance_common
from web.tasks import states as task_states
from web.tasks.backtest_queue import BacktestQueueError, WebBacktestQueue, WebWorkerSettings
from web.tasks.coordinator import SharedProgressState, SQLiteTaskStore, resolve_task_state_path

pytestmark = pytest.mark.integration


_STRATEGY_MUTATIONS = (
    ("POST", "/api/admin/strategies/upload", "install_uploaded_strategy", None),
    ("DELETE", "/api/admin/strategies/demo", "delete_strategy", None),
    ("PATCH", "/api/admin/strategies/demo", "rename_strategy", {"name": "renamed"}),
)


@pytest.fixture
def admin_task_app(tmp_path: Path, monkeypatch):
    store = SQLiteTaskStore(tmp_path / "task-state.sqlite3", lease_timeout_sec=30.0)
    backtest = WebBacktestQueue(store)
    maintenance = SharedProgressState(store=store, state_key="maintenance", current_key="current")
    monkeypatch.setattr(task_states, "BACKTEST_QUEUE", backtest)
    monkeypatch.setattr(maintenance_common, "MAINTENANCE_PROGRESS", maintenance)
    monkeypatch.setattr(admin_routes, "authorize_sensitive_request", lambda: None)
    app = Flask(__name__)
    app.register_blueprint(admin_routes.admin_api)
    return app, backtest, maintenance


def test_default_task_state_path_stays_inside_writable_web_data_directory() -> None:
    web_root = Path(__file__).resolve().parents[2] / "web"

    assert resolve_task_state_path({}) == web_root / "data" / "task_state.sqlite3"


def test_explicit_task_state_database_override_is_preserved() -> None:
    project_root = Path(__file__).resolve().parents[2]

    assert resolve_task_state_path({"WEB_TASK_STATE_DB": "output/custom-state.sqlite3"}) == (
        project_root / "output" / "custom-state.sqlite3"
    )


def test_cancel_targets_one_job_and_does_not_renew_a_legacy_heartbeat(tmp_path, monkeypatch):
    now = 100.0
    monkeypatch.setattr("web.tasks.store.time", SimpleNamespace(time=lambda: now, sleep=time.sleep))
    store = SQLiteTaskStore(tmp_path / "cancel.sqlite", lease_timeout_sec=10.0)
    state = SharedProgressState(store=store, state_key="chat", current_key="current")

    def start(job):
        return store.try_start(
            state_key="chat",
            exclusive_group="chat",
            current_key="current",
            owner_token=job,
            task_id=job,
            payload={"running": True, "status": "streaming"},
        )

    assert start("first")
    now += 5
    assert state.request_cancel(task_id="first", authorize=None)
    assert state.read() == {"running": True, "status": "streaming", "cancellation_requested": True}
    now += 4
    assert state.request_cancel(task_id="first", authorize=None)
    now += 2
    expired = state.read()
    assert expired["failed"] and not expired["running"] and not expired["cancelled"]
    assert expired["error"] == "task owner lease expired"
    assert start("second")
    assert not state.request_cancel(task_id="first", authorize=None)
    assert state.read() == {"running": True, "status": "streaming"}


def test_legacy_payload_with_pending_cleanup_still_blocks_exclusive_admission(tmp_path):
    store = SQLiteTaskStore(tmp_path / "cleanup.sqlite", lease_timeout_sec=10.0)
    old = SharedProgressState(store=store, state_key="old", current_key="current")
    next_state = SharedProgressState(store=store, state_key="next", current_key="current")
    pending = {"isolation_cleanup_pending": True, "legacy_metric": float("nan")}
    old_lease = old.start_task(total=0, initial_metadata=pending)
    assert old_lease is not None
    old_lease.finish()
    assert next_state.start_task(total=1) is None

    old.update_task(
        task_id=old_lease.task_id, transform=lambda payload: payload.update(isolation_cleanup_pending=False)
    )
    lease = next_state.start_task(total=1)
    assert lease is not None
    lease.finish()


@pytest.mark.parametrize(("method", "path", "service_name", "payload"), _STRATEGY_MUTATIONS)
def test_strategy_mutation_holds_exclusive_task_lease(
    admin_task_app, monkeypatch, method, path, service_name, payload
) -> None:
    app, backtest, maintenance = admin_task_app
    entered = threading.Event()
    release = threading.Event()

    def mutate(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=5.0)
        return {"name": "demo"}

    def request_mutation():
        with app.test_client() as client:
            return client.open(path, method=method, json=payload)

    monkeypatch.setattr(admin_routes, service_name, mutate)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(request_mutation)
        try:
            assert entered.wait(timeout=5.0)
            assert maintenance.is_running()
            with pytest.raises(BacktestQueueError, match="maintenance"):
                backtest.enqueue(["demo"], WebWorkerSettings())
            with app.test_client() as client:
                competing = client.open(path, method=method, json=payload)
            assert competing.status_code == 409
            assert competing.get_json()["error"] == "maintenance_running"
        finally:
            release.set()
            response = future.result(timeout=5.0)

    assert response.status_code == 200
    progress = maintenance.snapshot()
    assert progress["running"] is False
    assert progress["completed"] == 1
    assert progress["failed"] is False
    next_task = backtest.enqueue(["demo"], WebWorkerSettings())
    next_task.finish()


@pytest.mark.parametrize(("method", "path", "service_name", "payload"), _STRATEGY_MUTATIONS)
@pytest.mark.parametrize("unexpected", (False, True))
def test_strategy_mutation_releases_lease_after_service_error(
    admin_task_app, monkeypatch, method, path, service_name, payload, unexpected
) -> None:
    app, backtest, maintenance = admin_task_app

    def fail(*args, **kwargs):
        assert maintenance.is_running()
        if unexpected:
            raise RuntimeError("mutation failed")
        raise maintenance_common.MaintenanceRequestError("invalid strategy", status_code=422)

    monkeypatch.setattr(admin_routes, service_name, fail)
    with app.test_client() as client:
        response = client.open(path, method=method, json=payload)

    assert response.status_code == (500 if unexpected else 422)
    progress = maintenance.snapshot()
    assert progress["running"] is False
    assert progress["failed"] is True
    next_task = backtest.enqueue(["demo"], WebWorkerSettings())
    next_task.finish()


def test_invalid_strategy_rename_payload_releases_lease(admin_task_app) -> None:
    app, backtest, maintenance = admin_task_app
    with app.test_client() as client:
        response = client.patch("/api/admin/strategies/demo", json=[])

    assert response.status_code == 400
    assert response.get_json()["error"] == "payload must be a JSON object"
    progress = maintenance.snapshot()
    assert progress["running"] is False
    assert progress["completed"] == 1
    assert progress["failed"] is True
    next_task = backtest.enqueue(["demo"], WebWorkerSettings())
    next_task.finish()


@pytest.mark.parametrize(("method", "path", "service_name", "payload"), _STRATEGY_MUTATIONS)
def test_strategy_mutation_rejects_existing_backtest(
    admin_task_app, monkeypatch, method, path, service_name, payload
) -> None:
    app, backtest, maintenance = admin_task_app
    calls = []
    monkeypatch.setattr(admin_routes, service_name, lambda *args, **kwargs: calls.append(args))
    task = backtest.enqueue(["demo"], WebWorkerSettings())
    try:
        with app.test_client() as client:
            response = client.open(path, method=method, json=payload)
        assert response.status_code == 409
        assert response.get_json()["error"] == "backtest_running"
        assert calls == []
        assert maintenance.is_running() is False
        assert backtest.latest_active()["task_id"] == task.task_id
    finally:
        task.finish()
