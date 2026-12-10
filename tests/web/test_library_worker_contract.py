from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from web.library import worker_process as library_worker_process
from web.library.worker import _watch_lease
from web.library.worker_contract import (
    WORKER_PROTOCOL_VERSION,
    WorkerJob,
    WorkerProtocolError,
    WorkerResult,
    WorkerSetup,
    WorkerShutdown,
    decode_command,
    encode_message,
    parse_message,
)
from web.library.worker_process import LibraryWorkerProcess
from web.tasks.coordinator import SharedProgressState, SQLiteTaskStore
from web.tasks.lease import TaskLeaseBinding, TaskOwnershipError


@pytest.fixture
def job(tmp_path: Path) -> WorkerJob:
    return WorkerJob(
        task_id="task-a",
        job_id=1,
        name="alpha",
        date_overrides={"start_time": "20250101"},
        preflight_window={"start_time": "20250101", "end_time": "20250201"},
        result_path=tmp_path / "result.json",
    )


def test_commands_roundtrip_and_keep_partial_date_overrides(job: WorkerJob, tmp_path: Path) -> None:
    binding = TaskLeaseBinding(tmp_path / "tasks.sqlite3", "state-a", "current", 60, "task-a", "secret-owner")
    for command in (WorkerSetup(binding, 512 * 1024**2, 1, tmp_path), job, WorkerShutdown(job.task_id)):
        assert decode_command(parse_message(encode_message(command))) == command
    assert "secret-owner" not in repr(binding)
    assert decode_command(replace(job, date_overrides={"end_time": "20250201"}).to_payload()).date_overrides == {
        "end_time": "20250201"
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": WORKER_PROTOCOL_VERSION + 1},
        {"schema_version": True},
        {"kind": "unknown"},
        {"extra": 1},
        {"job_id": True},
        {"job_id": 0},
        {"task_id": ""},
        {"name": "../alpha"},
        {"result_path": "relative.json"},
        {"date_overrides": {"start_time": "20250230"}},
        {"date_overrides": {"start_time": "2025-01-01"}},
        {"preflight_window": {"start_time": "20250101"}},
        {"preflight_window": {"start_time": "20250201", "end_time": "20250101"}},
    ],
)
def test_invalid_job_commands_are_rejected(job: WorkerJob, changes: dict) -> None:
    with pytest.raises(WorkerProtocolError):
        decode_command({**job.to_payload(), **changes})


@pytest.mark.parametrize(
    "raw",
    [
        "{",
        "[]",
        '{"kind":"job","kind":"shutdown"}',
        '{"binding":{"task_id":"a","task_id":"b"}}',
        '{"value":NaN}',
        '{"value":Infinity}',
    ],
)
def test_invalid_wire_json_is_rejected(raw: str) -> None:
    with pytest.raises(WorkerProtocolError):
        parse_message(raw)


@pytest.mark.parametrize(
    "field,value", [("memory_bytes", True), ("memory_bytes", 0), ("kernel_threads", 1.5), ("kernel_threads", -1)]
)
def test_setup_rejects_invalid_resource_budgets(tmp_path: Path, field: str, value: object) -> None:
    setup = WorkerSetup(
        TaskLeaseBinding(tmp_path / "tasks.db", "state", "current", 60, "task", "owner"), 1024, 1, tmp_path
    )
    with pytest.raises(WorkerProtocolError):
        decode_command({**setup.to_payload(), field: value})


@pytest.mark.parametrize("duration", [True, -1, float("nan"), float("inf"), 10**400])
def test_result_rejects_invalid_duration(job: WorkerJob, duration: object) -> None:
    payload = WorkerResult(job.task_id, job.job_id, job.name, "completed", 1).to_payload()
    payload["result"]["duration_sec"] = duration
    with pytest.raises(WorkerProtocolError):
        WorkerResult.from_payload(payload)


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "unknown"},
        {"publication_required": True},
        {"publication_required": "yes"},
        {"error": {}},
        {"worker": {"pid": 1}},
    ],
)
def test_result_rejects_invalid_status_and_metadata(job: WorkerJob, changes: dict) -> None:
    payload = WorkerResult(job.task_id, job.job_id, job.name, "completed", 1).to_payload()
    payload["result"].update(changes)
    with pytest.raises(WorkerProtocolError):
        WorkerResult.from_payload(payload)


def test_result_roundtrip_preserves_public_result_and_failure_publication(job: WorkerJob) -> None:
    result = {
        "name": job.name,
        "status": "failed",
        "duration_sec": 0.5,
        "error": "stopped",
        "publication_required": True,
    }
    message = WorkerResult.from_run_result(job, result)
    decoded = WorkerResult.from_payload(parse_message(encode_message(message)))
    assert decoded == message
    assert decoded.to_run_result() == {**result, "module": ""}


@pytest.mark.parametrize("changes", [{"task_id": "other"}, {"job_id": 2}, {"name": "beta"}])
def test_parent_rejects_results_from_another_job(job: WorkerJob, changes: dict) -> None:
    message = replace(WorkerResult(job.task_id, job.job_id, job.name, "completed", 1), **changes)
    job.result_path.write_text(encode_message(message), encoding="utf-8")
    worker = object.__new__(LibraryWorkerProcess)
    worker.job = job
    worker.result_path = job.result_path
    worker.started = time.monotonic()
    with pytest.raises(WorkerProtocolError, match="identity mismatch"):
        worker.poll(10)
    assert job.result_path.is_file()


def test_parent_rejects_invalid_envelope_before_consuming_result(job: WorkerJob) -> None:
    payload = WorkerResult(job.task_id, job.job_id, job.name, "completed", 1).to_payload()
    payload["schema_version"] = WORKER_PROTOCOL_VERSION + 1
    job.result_path.write_text(json.dumps(payload), encoding="utf-8")
    worker = object.__new__(LibraryWorkerProcess)
    worker.job = job
    worker.result_path = job.result_path
    worker.started = time.monotonic()
    with pytest.raises(WorkerProtocolError, match="version"):
        worker.poll(10)
    assert job.result_path.is_file()


@pytest.mark.parametrize("child_error", ["exited", "denied", "over_budget"])
def test_memory_monitor_tolerates_exited_descendants_but_fails_closed(
    job: WorkerJob, monkeypatch: pytest.MonkeyPatch, child_error: str
) -> None:
    import psutil

    def memory_info():
        if child_error == "exited":
            raise psutil.NoSuchProcess(2)
        if child_error == "denied":
            raise psutil.AccessDenied(2)
        return SimpleNamespace(rss=100)

    resident = SimpleNamespace(
        memory_info=lambda: SimpleNamespace(rss=10),
        children=lambda **kwargs: [SimpleNamespace(memory_info=memory_info)],
    )
    monkeypatch.setattr(psutil, "Process", lambda pid: resident)
    worker = object.__new__(LibraryWorkerProcess)
    worker.started = time.monotonic()
    worker.result_path = job.result_path
    worker.process = SimpleNamespace(pid=1, poll=lambda: None)
    worker.memory_limit = 100
    if child_error == "exited":
        assert worker.poll(10) is None
    else:
        with pytest.raises(MemoryError if child_error == "over_budget" else RuntimeError):
            worker.poll(10)


@pytest.mark.parametrize("field", ["private", "peak_pagefile", "peak_wset"])
def test_worker_limit_includes_paged_out_allocations_and_short_peaks(job, monkeypatch, field):
    import psutil

    fields = {"rss": 10, "private": 20, "peak_pagefile": 20, "peak_wset": 10}
    fields[field] = 101
    resident = SimpleNamespace(memory_info=lambda: SimpleNamespace(**fields), children=lambda **kwargs: [])
    monkeypatch.setattr(psutil, "Process", lambda pid: resident)
    worker = object.__new__(LibraryWorkerProcess)
    worker.started = time.monotonic()
    worker.result_path = job.result_path
    worker.process = SimpleNamespace(pid=1, poll=lambda: None)
    worker.memory_limit = 100
    with pytest.raises(MemoryError, match="private_commit="):
        worker.poll(10)


def test_completed_worker_result_reports_memory_and_still_checks_the_limit(job, monkeypatch):
    import psutil

    info = SimpleNamespace(rss=30, private=50, peak_wset=60, peak_pagefile=80)
    resident = SimpleNamespace(memory_info=lambda: info, children=lambda **kwargs: [])
    monkeypatch.setattr(psutil, "Process", lambda pid: resident)
    job.result_path.write_text(encode_message(WorkerResult(job.task_id, job.job_id, job.name, "completed", 1)))
    worker = object.__new__(LibraryWorkerProcess)
    worker.job = job
    worker.started = time.monotonic()
    worker.result_path = job.result_path
    worker.process = SimpleNamespace(pid=1, poll=lambda: None)
    worker.memory_limit = 100
    result = worker.poll(10)
    assert result["worker"]["memory"]["private_commit_bytes"] == 50
    assert result["worker"]["memory"]["process_peak_private_commit_bytes"] == 80

    job.result_path.write_text(encode_message(WorkerResult(job.task_id, job.job_id, job.name, "completed", 1)))
    info.private = 101
    with pytest.raises(MemoryError):
        worker.poll(10)


@pytest.mark.parametrize("resource", ["physical", "commit"])
def test_system_memory_pressure_allows_reclaim_but_stops_sustained_exhaustion(monkeypatch, resource):
    clock = [1.0]
    memory = {"physical": 100, "commit": 100}
    memory[resource] = 0
    monkeypatch.setattr(library_worker_process.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(library_worker_process, "available_memory_bytes", lambda: memory["physical"])
    monkeypatch.setattr(library_worker_process, "available_commit_bytes", lambda: memory["commit"])
    worker = object.__new__(LibraryWorkerProcess)
    worker.minimum_physical_bytes = 10
    worker.minimum_commit_bytes = 10
    worker.memory_pressure_since = None
    worker._check_system_pressure()
    clock[0] = 5.0
    worker._check_system_pressure()
    memory[resource] = 100
    worker._check_system_pressure()
    assert worker.memory_pressure_since is None
    memory[resource] = 0
    clock[0] = 10.0
    worker._check_system_pressure()
    clock[0] = 16.0
    with pytest.raises(MemoryError, match="sustained system memory pressure"):
        worker._check_system_pressure()


def test_public_binding_attaches_same_owner_and_rejects_stale_or_foreign_lease(tmp_path: Path) -> None:
    store = SQLiteTaskStore(tmp_path / "tasks.db", lease_timeout_sec=60)
    state = SharedProgressState(store=store, state_key="backtest", current_key="current")
    other_state = SharedProgressState(store=store, state_key="maintenance", current_key="current")
    lease = state.start_task(total=1)
    assert lease is not None
    try:
        binding = lease.worker_binding()
        assert state.task_store is store
        attached = SharedProgressState.attach_worker(binding)
        attached.set_current("alpha")
        assert state.snapshot()["current"] == "alpha"
        with pytest.raises(TaskOwnershipError):
            other_state.export_worker_binding(lease)
        with pytest.raises(TaskOwnershipError):
            SharedProgressState.attach_worker(replace(binding, owner_token="foreign"))
    finally:
        lease.stop_heartbeat()
        lease.cancel()
    with pytest.raises(TaskOwnershipError):
        SharedProgressState.attach_worker(binding)
    with pytest.raises(TaskOwnershipError):
        lease.worker_binding()


@pytest.mark.parametrize("invalid", [None, "cancel", "expired", "foreign", "missing", "finished"])
def test_worker_watchdog_checks_owner_without_renewing_the_parent(tmp_path, monkeypatch, invalid):
    import web.library.worker as worker_module

    store = SQLiteTaskStore(tmp_path / "watchdog.sqlite3", lease_timeout_sec=60)
    state = SharedProgressState(store=store, state_key="backtest", current_key="current")
    lease = state.start_task(total=1)
    assert lease is not None
    binding = lease.worker_binding()
    lease.stop_heartbeat()
    if invalid == "cancel":
        lease.update_metadata(cancellation_requested=True)
    elif invalid == "expired":
        with store._connect() as connection:
            row = connection.execute("SELECT * FROM web_task_state WHERE state_key = 'backtest'").fetchone()
            payload = store._row_payload(row)
            payload["updated_at"] = time.time() - 120
            connection.execute(
                "UPDATE web_task_state SET updated_at = ?, payload_json = ? WHERE state_key = 'backtest'",
                (payload["updated_at"], json.dumps(payload)),
            )
    elif invalid == "foreign":
        binding = replace(binding, owner_token="another-owner")
    elif invalid == "missing":
        binding = replace(binding, state_key="missing")
    elif invalid == "finished":
        lease.finish()
    with store._connect() as connection:
        before = tuple(connection.execute("SELECT * FROM web_task_state").fetchone())
    exits = []
    monkeypatch.setattr(worker_module, "_exit_worker", exits.append)
    waits = iter([False, True])
    _watch_lease(binding, SimpleNamespace(wait=lambda _seconds: next(waits)))
    assert exits == ([] if invalid is None else [1])
    with store._connect() as connection:
        after = tuple(connection.execute("SELECT * FROM web_task_state").fetchone())
    assert after == before


@pytest.mark.parametrize("failure", ["initialize", "read"])
def test_worker_watchdog_stops_on_unreadable_task_store(tmp_path, monkeypatch, failure):
    import web.library.worker as worker_module
    import web.tasks.store as store_module

    binding = TaskLeaseBinding(
        state_db=tmp_path / "tasks.sqlite3",
        state_key="backtest",
        current_key="current",
        lease_timeout_sec=60,
        task_id="task",
        owner_token="owner",
    )

    def unavailable(*args, **kwargs):
        raise OSError("task store unavailable")

    if failure == "initialize":
        monkeypatch.setattr(store_module, "SQLiteTaskStore", unavailable)
    else:
        monkeypatch.setattr(store_module.SQLiteTaskStore, "is_active_owner", unavailable)
    exits = []
    monkeypatch.setattr(worker_module, "_exit_worker", exits.append)
    _watch_lease(binding, SimpleNamespace(wait=lambda _seconds: False))
    assert exits == [1]
