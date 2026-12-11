import hashlib
import io
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import pytest

from strategies.isolation.client import IsolationExecutionError
from web.domains.codex.execution import isolation_lifecycle as lifecycle
from web.strategies import execution_trust as trust
from web.tasks.backtest_queue import BacktestQueueError, WebBacktestQueue, WebWorkerSettings
from web.tasks.lease import task_lease_scope
from web.tasks.progress import SharedProgressState
from web.tasks.store import SQLiteTaskStore


def test_deployment_trust_is_bound_to_actual_path_and_content():
    path = trust.ROOT / "strategy_library/builtin/offline_smoke.py"
    cfg = SimpleNamespace(strategy=SimpleNamespace(module=str(path)))
    with trust.strategy_execution_port(cfg) as arguments:
        assert arguments is None
    assert trust._trusted(path, "0" * 64) is False


@pytest.fixture
def owned_library_run(tmp_path):
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=60))
    lease = owner.enqueue(["fixture"], WebWorkerSettings())
    try:
        yield owner, lease
    finally:
        lease.stop_heartbeat()
        if owner.get(lease.task_id).get("running"):
            lease.cancel()


def test_stopped_replacement_keeps_its_sandboxes_after_a_stale_recovery_listing(owned_library_run, monkeypatch):
    owner, lease = owned_library_run
    binding = lease.worker_binding()
    lease.update_metadata(active_sandbox_names=["previous-unit"], isolation_cleanup_pending=True)
    lease.cancel()
    listed = owner.store.flagged_owners

    def replace_after_listing(**query):
        original = listed(**query)
        with owner.store.connection(write=True) as conn:
            record = owner.store.read_record(conn, state_key=binding.state_key, task_id=binding.task_id)
            record.payload.update(active_sandbox_names=[], isolation_cleanup_pending=False)
            owner.store.write_record(conn, record)
        assert owner.store.try_start(
            state_key=binding.state_key,
            exclusive_group="test",
            current_key="current",
            task_id="replacement",
            owner_token="new-owner",
            payload={"running": True, "active_sandbox_names": ["replacement-unit"], "isolation_cleanup_pending": True},
        )
        owner.store.mutate(
            state_key=binding.state_key,
            task_id="replacement",
            owner_token="new-owner",
            transform=lambda payload: payload.update(running=False),
        )
        return original

    monkeypatch.setattr(owner.store, "flagged_owners", replace_after_listing)
    monkeypatch.setattr(lifecycle, "remove_owned_container", lambda *_: pytest.fail("replacement unit removed"))
    with pytest.raises(IsolationExecutionError, match="sandbox_owner_changed"):
        lifecycle.reconcile_pending_sandboxes(owner.store, binding.state_key)
    assert owner.store.read(binding.state_key)["active_sandbox_names"] == ["replacement-unit"]


def test_recovery_keeps_maintenance_excluded_until_acknowledgement(owned_library_run, monkeypatch):
    owner, lease = owned_library_run
    binding = lease.worker_binding()
    names = lifecycle.library_sandbox_names(binding, "a" * 32, 1)
    lease.update_metadata(active_sandbox_names=names, isolation_cleanup_pending=True)
    lease.cancel()
    blocked, release = threading.Event(), threading.Event()

    def remove(_docker, name):
        blocked.set()
        assert release.wait(timeout=5)
        return True

    maintenance = SharedProgressState(store=owner.store, state_key="maintenance", current_key="current")
    monkeypatch.setattr(lifecycle, "remove_owned_container", remove)
    with ThreadPoolExecutor(max_workers=1) as workers:
        recovery = workers.submit(lifecycle.reconcile_pending_sandboxes, owner.store, binding.state_key)
        try:
            assert blocked.wait(timeout=5)
            assert maintenance.start_task(total=1) is None
        finally:
            release.set()
        assert recovery.result(timeout=5) == 1
    replacement = maintenance.start_task(total=1)
    assert replacement is not None
    replacement.cancel()


def test_partial_cleanup_of_expired_worker_preserves_the_persisted_heartbeat(owned_library_run, monkeypatch):
    owner, lease = owned_library_run
    binding = lease.worker_binding()
    lease.stop_heartbeat()
    names = lifecycle.library_sandbox_names(binding, "a" * 32, 1)
    lease.update_metadata(active_sandbox_names=names, isolation_cleanup_pending=True)
    with owner.store.connection(write=True) as conn:
        conn.execute(
            "UPDATE web_task_state SET updated_at=1, payload_json=json_remove(payload_json, '$.updated_at') "
            "WHERE state_key=?",
            (binding.state_key,),
        )
    monkeypatch.setattr(lifecycle, "remove_owned_container", lambda *_: True)
    lifecycle.cleanup_library_sandboxes(binding, names[:1])
    with owner.store.connection() as conn:
        row = conn.execute(
            "SELECT updated_at, payload_json FROM web_task_state WHERE state_key=?", (binding.state_key,)
        ).fetchone()
    assert row["updated_at"] == 1
    payload = json.loads(row["payload_json"])
    assert "updated_at" not in payload
    assert payload["isolation_cleanup_pending"] and payload["active_sandbox_names"] == names[1:]


def test_library_sandbox_names_bind_owner_worker_job_and_role(owned_library_run):
    _owner, lease = owned_library_run
    binding = lease.worker_binding()
    names = lifecycle.library_sandbox_names(binding, "a" * 32, 1)
    assert len(set(names)) == 2
    assert names == lifecycle.library_sandbox_names(binding, "a" * 32, 1)
    assert set(names).isdisjoint(lifecycle.library_sandbox_names(binding, "b" * 32, 1))
    assert set(names).isdisjoint(lifecycle.library_sandbox_names(binding, "a" * 32, 2))
    assert set(names).isdisjoint(lifecycle.library_sandbox_names(replace(binding, owner_token="other"), "a" * 32, 1))
    with pytest.raises(ValueError, match="job identity"):
        lifecycle.library_sandbox_names(binding, True, 1)


def test_library_units_are_persisted_before_launch_and_cleanup_preserves_sibling(owned_library_run, monkeypatch):
    owner, lease = owned_library_run
    binding = lease.worker_binding()
    sibling = lifecycle.library_sandbox_names(binding, "b" * 32, 1)
    lease.update_metadata(active_sandbox_names=sibling, isolation_cleanup_pending=True)
    removed = []
    monkeypatch.setattr(lifecycle, "remove_owned_container", lambda _docker, name: removed.append(name) or True)
    with (
        task_lease_scope(lease),
        lifecycle.library_sandbox_job("a" * 32, 1),
        lifecycle.library_sandbox_ownership(2) as names,
    ):
        assert names == lifecycle.library_sandbox_names(binding, "a" * 32, 1)
        state = owner.get(lease.task_id)
        assert state["isolation_cleanup_pending"]
        assert set(state["active_sandbox_names"]) == set(names + sibling)
    state = owner.get(lease.task_id)
    assert state["active_sandbox_names"] == sorted(sibling, key=str.casefold)
    assert state["isolation_cleanup_pending"]
    assert removed == names
    lifecycle.cleanup_library_sandboxes(binding, sibling)
    assert not owner.get(lease.task_id)["isolation_cleanup_pending"]
    # Parent and EOF watcher can acknowledge the same completed job safely.
    lifecycle.cleanup_library_sandboxes(binding, names)
    assert removed == names + sibling


@pytest.mark.parametrize("primary", [False, True])
def test_library_cleanup_failure_stays_durable_and_preserves_primary(owned_library_run, monkeypatch, primary):
    owner, lease = owned_library_run
    monkeypatch.setattr(lifecycle, "remove_owned_container", lambda *_args: False)
    expected, message = (ValueError, "original") if primary else (IsolationExecutionError, "cleanup_unconfirmed")
    with pytest.raises(expected, match=message):
        with (
            task_lease_scope(lease),
            lifecycle.library_sandbox_job("a" * 32, 1),
            lifecycle.library_sandbox_ownership(1),
        ):
            if primary:
                raise ValueError("original")
    state = owner.get(lease.task_id)
    assert state["isolation_cleanup_pending"] and len(state["active_sandbox_names"]) == 1


def test_library_cancelled_owner_cannot_launch_another_sandbox(owned_library_run):
    owner, lease = owned_library_run
    lease.update_metadata(cancellation_requested=True)
    with pytest.raises(IsolationExecutionError, match="task_cancelled"):
        with task_lease_scope(lease), lifecycle.library_sandbox_ownership(1):
            pytest.fail("cancelled task entered the launch boundary")
    assert not owner.get(lease.task_id).get("active_sandbox_names")


def test_next_library_admission_recovers_stopped_units_and_leaves_live_owner(owned_library_run, monkeypatch):
    owner, lease = owned_library_run
    names = lifecycle.library_sandbox_names(lease.worker_binding(), "a" * 32, 1)
    lease.update_metadata(active_sandbox_names=names, isolation_cleanup_pending=True)
    removed = []
    monkeypatch.setattr(lifecycle, "remove_owned_container", lambda _docker, name: removed.append(name) or True)
    # Live requests may coexist; they must never be reconciled as orphans.
    other = owner.enqueue(["other"], WebWorkerSettings())
    other.cancel()
    assert removed == []
    lease.cancel()
    recovered = owner.enqueue(["recovered"], WebWorkerSettings())
    try:
        assert removed == names
        assert not owner.get(lease.task_id)["isolation_cleanup_pending"]
    finally:
        recovered.cancel()


def test_library_cleanup_failure_blocks_new_admission(owned_library_run, monkeypatch):
    owner, lease = owned_library_run
    lease.update_metadata(
        active_sandbox_names=lifecycle.library_sandbox_names(lease.worker_binding(), "a" * 32, 1),
        isolation_cleanup_pending=True,
    )
    lease.cancel()
    monkeypatch.setattr(lifecycle, "remove_owned_container", lambda *_args: False)
    with pytest.raises(BacktestQueueError, match="cleanup_unconfirmed") as caught:
        owner.enqueue(["blocked"], WebWorkerSettings())
    assert caught.value.status_code == 503
    assert owner.get(lease.task_id)["isolation_cleanup_pending"]


def test_library_admission_recovers_a_stopped_codex_owner(owned_library_run, monkeypatch):
    owner, previous = owned_library_run
    previous.cancel()
    from web.tasks.progress import SharedProgressState

    codex = SharedProgressState(store=owner.store, state_key="codex-run:cross-cleanup", current_key="current")
    lease = codex.start_task(total=1, task_id="cross-cleanup")
    assert lease is not None
    lease.update_metadata(active_sandbox_names=["fixture-codex-sandbox"], isolation_cleanup_pending=True)
    lease.cancel()
    removed = []
    monkeypatch.setattr(lifecycle, "remove_owned_container", lambda _docker, name: removed.append(name) or True)
    resumed = owner.enqueue(["after-cleanup"], WebWorkerSettings())
    try:
        assert removed == ["fixture-codex-sandbox"]
        assert not codex.snapshot()["isolation_cleanup_pending"]
    finally:
        resumed.cancel()


def test_unconfirmed_library_cleanup_keeps_maintenance_excluded(owned_library_run, monkeypatch):
    owner, lease = owned_library_run
    binding = lease.worker_binding()
    names = lifecycle.library_sandbox_names(binding, "a" * 32, 1)
    lease.update_metadata(active_sandbox_names=names, isolation_cleanup_pending=True)
    lease.cancel()
    maintenance = SharedProgressState(store=owner.store, state_key="maintenance", current_key="current")
    assert maintenance.start_task(total=1) is None
    monkeypatch.setattr(lifecycle, "remove_owned_container", lambda *_args: True)
    lifecycle.cleanup_library_sandboxes(binding, names)
    maintenance_lease = maintenance.start_task(total=1)
    assert maintenance_lease is not None
    maintenance_lease.cancel()


def test_worker_connection_loss_denies_success_until_failed_coordinator_finishes(owned_library_run):
    from web.tasks.lease import WorkerConnectionLost

    owner, lease = owned_library_run
    binding = lease.worker_binding()
    owner.store.fail_worker_connection(
        state_key=binding.state_key, task_id=binding.task_id, owner_token=binding.owner_token
    )
    state = owner.get(lease.task_id)
    assert state["running"] and state["failed"] and not state["cancellation_requested"]
    with pytest.raises(WorkerConnectionLost, match="connection lost"):
        lease.publish(lambda: pytest.fail("success published after parent EOF"))
    with pytest.raises(WorkerConnectionLost, match="connection lost"):
        lease.checkpoint()
    maintenance = SharedProgressState(store=owner.store, state_key="maintenance", current_key="current")
    assert maintenance.start_task(total=1) is None
    assert lease.publish(lambda: "failure diagnostic", failure=True) == "failure diagnostic"
    lease.append_result({"status": "failed", "error": "worker control connection lost"})
    lease.finish()
    assert owner.get(lease.task_id)["status"] == "failed"
    next_task = maintenance.start_task(total=1)
    assert next_task is not None
    next_task.cancel()


def test_failure_publication_does_not_bypass_user_cancellation(owned_library_run):
    from web.tasks.lease import TaskOwnershipError

    _owner, lease = owned_library_run
    lease.update_metadata(cancellation_requested=True)
    with pytest.raises(TaskOwnershipError, match="cancellation requested"):
        lease.publish(lambda: pytest.fail("cancelled task published"), failure=True)


def test_connection_loss_between_progress_read_and_checkpoint_finishes_failed(owned_library_run, monkeypatch):
    from web.library import runtime as library_runtime
    from web.library.queue_runtime import run_queued_library_task

    owner, lease = owned_library_run
    binding = lease.worker_binding()
    original_get = owner.get
    first = True

    def lose_connection_after_read(task_id):
        nonlocal first
        payload = original_get(task_id)
        if first:
            first = False
            owner.store.fail_worker_connection(
                state_key=binding.state_key, task_id=binding.task_id, owner_token=binding.owner_token
            )
        return payload

    monkeypatch.setattr(owner, "get", lose_connection_after_read)
    monkeypatch.setattr(library_runtime, "publish_library_failure", lambda _name, **kwargs: kwargs["error"])
    run_queued_library_task(
        owner=owner, lease=lease, names=["fixture"], dates={}, windows={}, settings=WebWorkerSettings()
    )
    state = original_get(lease.task_id)
    assert state["status"] == "failed" and not state["running"] and not state["cancelled"]
    assert state["results"][0]["status"] == "failed"
    assert "connection lost" in state["results"][0]["error"]


@pytest.mark.parametrize("cleaned", [False, True])
def test_forced_library_worker_exit_cleans_durable_job_and_closes_handles(owned_library_run, monkeypatch, cleaned):
    from web.library import worker_process as library_worker_process

    owner, lease = owned_library_run
    binding = lease.worker_binding()
    worker = object.__new__(library_worker_process.LibraryWorkerProcess)
    worker.binding = binding
    worker.worker_id = "a" * 32
    worker.process = SimpleNamespace(pid=23456, stdin=io.BytesIO(), poll=lambda: 0)
    worker.job_number = 1
    worker.log = io.BytesIO()
    worker._closed = False
    names = lifecycle.library_sandbox_names(binding, worker.worker_id, worker.job_number)
    lease.update_metadata(active_sandbox_names=names, isolation_cleanup_pending=True)
    events = []
    monkeypatch.setattr(library_worker_process, "terminate_worker_tree", lambda _process: events.append("stopped"))

    def remove(_docker, name):
        assert events[0] == "stopped"
        events.append(name)
        return cleaned

    monkeypatch.setattr(lifecycle, "remove_owned_container", remove)
    if cleaned:
        worker.close(force=True)
        assert worker._closed
        worker.close(force=True)
        assert events == ["stopped", *names]
    else:
        with pytest.raises(IsolationExecutionError, match="cleanup_unconfirmed"):
            worker.close(force=True)
        assert not worker._closed
    assert worker.log.closed and worker.process.stdin.closed
    assert owner.get(lease.task_id)["isolation_cleanup_pending"] is not cleaned


@pytest.mark.parametrize("during_removal", [False, True])
def test_library_cleanup_rechecks_owner_without_erasing_replacement(owned_library_run, monkeypatch, during_removal):
    owner, lease = owned_library_run
    binding = lease.worker_binding()
    names = lifecycle.library_sandbox_names(binding, "a" * 32, 1)
    lease.update_metadata(active_sandbox_names=names, isolation_cleanup_pending=True)
    removed = []

    def change_owner():
        with owner.store._write_transaction() as connection:
            connection.execute(
                "UPDATE web_task_state SET owner_token = ? WHERE state_key = ?", ("replacement", binding.state_key)
            )

    def remove(_docker, name):
        removed.append(name)
        change_owner()
        return True

    monkeypatch.setattr(lifecycle, "remove_owned_container", remove)
    if not during_removal:
        change_owner()
    try:
        with pytest.raises(IsolationExecutionError, match="owner_changed"):
            lifecycle.cleanup_library_sandboxes(binding, names)
        assert removed == (names if during_removal else [])
        assert owner.get(lease.task_id)["active_sandbox_names"] == names
    finally:
        with owner.store._write_transaction() as connection:
            connection.execute(
                "UPDATE web_task_state SET owner_token = ? WHERE state_key = ?",
                (binding.owner_token, binding.state_key),
            )


@pytest.mark.parametrize("value", ["web.domains.codex.service", "../private.py", "C:/private/strategy.py", "os"])
def test_private_or_arbitrary_server_paths_are_not_admitted_strategy_sources(value):
    with pytest.raises(IsolationExecutionError, match="not_admitted"):
        trust._source_path(value)


def test_renaming_a_source_does_not_register_deployment_trust(tmp_path):
    import hashlib

    source = (trust.ROOT / "strategy_library/builtin/offline_smoke.py").read_bytes()
    copied = tmp_path / "official-looking.py"
    copied.write_bytes(source)
    assert trust._trusted(copied, hashlib.sha256(source).hexdigest()) is False


def test_operator_registered_relocated_source_requires_unchanged_bytes(tmp_path, monkeypatch):
    source = tmp_path / "deployed.py"
    source.write_bytes(b"raise AssertionError('path validation must not execute source')\n")
    manifest = tmp_path / "deployment.json"
    entry = {"path": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    manifest.write_text(json.dumps({"version": 1, "trusted_sources": [entry]}), encoding="utf-8")
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", str(manifest))
    cfg = SimpleNamespace(strategy=SimpleNamespace(module=str(source)))
    with trust.strategy_execution_port(cfg) as arguments:
        assert arguments is None
    source.write_bytes(b"changed\n")
    with pytest.raises(IsolationExecutionError, match="not_admitted"):
        trust._source_path(str(source))
    with pytest.raises(IsolationExecutionError, match="not_admitted"):
        trust._source_path(str(tmp_path / "unregistered.py"))


def test_trusted_source_is_rechecked_after_the_session_finishes(tmp_path, monkeypatch):
    source = tmp_path / "deployed.py"
    source.write_bytes(b"raise AssertionError('must not execute during trust checks')\n")
    manifest = tmp_path / "deployment.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "trusted_sources": [{"path": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", str(manifest))
    cfg = SimpleNamespace(strategy=SimpleNamespace(module=str(source)))
    with pytest.raises(IsolationExecutionError, match="strategy_source_changed"):
        with trust.strategy_execution_port(cfg) as descriptor:
            assert descriptor is None
            source.write_bytes(b"changed during execution\n")


@pytest.mark.parametrize("engine,count", [("slot_broker", 1), ("target_weight", 2)])
def test_untrusted_descriptor_owns_separate_feature_and_decision_sessions(tmp_path, monkeypatch, engine, count):
    source = tmp_path / "strategy_library" / "published" / "user" / "strategy.py"
    source.parent.mkdir(parents=True)
    source.write_text("raise AssertionError('source is never imported in the host')", encoding="utf-8")
    monkeypatch.setattr(trust, "ROOT", tmp_path)
    manifest = tmp_path / "deployment.json"
    manifest.write_text(json.dumps({"version": 1, "trusted_sources": []}), encoding="utf-8")
    monkeypatch.setattr(trust, "MANIFEST", manifest)
    monkeypatch.delenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", raising=False)
    sessions, closed, descriptors = [], [], []

    class Session:
        def __init__(self, **kwargs):
            sessions.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            closed.append(self)

    def descriptor(**kwargs):
        assert kwargs["session"] is sessions[0]
        assert kwargs["decision_session"] is (sessions[1] if count == 2 else None)
        assert kwargs["source_path"] == source
        assert not closed
        result = SimpleNamespace(strategy=object())
        descriptors.append(result)
        return result

    monkeypatch.setattr("strategies.isolation.client.DockerStrategySession", Session)
    monkeypatch.setattr("strategies.isolation.adapter.isolated_descriptor", descriptor)
    cfg = SimpleNamespace(
        strategy=SimpleNamespace(module=str(source)),
        portfolio=SimpleNamespace(engine=engine),
        run=SimpleNamespace(run_mode="curve"),
    )
    with trust.strategy_execution_port(cfg) as actual:
        assert actual is descriptors[0]
        assert len(sessions) == count
        assert closed == []
    assert closed == list(reversed(sessions))


def test_invalid_sandbox_limits_fail_before_library_ownership(tmp_path, monkeypatch):
    from web.tasks.backtest_queue import WebWorkerSettings

    source = tmp_path / "strategy.py"
    source.write_text("# candidate\n", encoding="utf-8")
    monkeypatch.setattr(trust, "_source_path", lambda _module: source)
    monkeypatch.setattr(trust, "_trusted", lambda *_args: False)
    settings = WebWorkerSettings(memory_bytes=64 * 1024**2)
    monkeypatch.setattr(WebWorkerSettings, "from_environment", lambda: settings)
    monkeypatch.setattr(
        "web.domains.codex.execution.isolation_lifecycle.library_sandbox_ownership",
        lambda _count: pytest.fail("registered a sandbox with invalid limits"),
    )
    cfg = SimpleNamespace(
        strategy=SimpleNamespace(module=str(source)),
        portfolio=SimpleNamespace(engine="slot_broker"),
        run=SimpleNamespace(run_mode="curve"),
    )

    with pytest.raises(ValueError, match="invalid sandbox memory limit"):
        with trust.strategy_execution_port(cfg):
            pytest.fail("accepted invalid sandbox limits")


@pytest.mark.parametrize(
    "record",
    [
        {"version": True, "trusted_sources": []},
        {"version": 1, "trusted_sources": [], "allow_any": True},
        {"version": 1, "trusted_sources": {}},
        {"version": 1, "trusted_sources": [{"path": "a.py", "sha256": "bad"}]},
        {"version": 1, "trusted_sources": [{"path": "a.py", "sha256": "0" * 64}] * 2},
    ],
)
def test_deployment_registry_rejects_ambiguous_or_unbounded_configuration(tmp_path, monkeypatch, record):
    manifest = tmp_path / "deployment.json"
    manifest.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", str(manifest))
    with pytest.raises(IsolationExecutionError, match="manifest_invalid"):
        trust._deployment_entries()
    manifest.write_bytes(b" " * 65537)
    with pytest.raises(IsolationExecutionError, match="manifest_invalid"):
        trust._deployment_entries()
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", "relative.json")
    with pytest.raises(IsolationExecutionError, match="manifest_invalid"):
        trust._deployment_entries()


@pytest.mark.external_evidence
def test_unknown_library_python_is_loaded_only_in_a_real_container(pytestconfig, monkeypatch, tmp_path):
    import hashlib
    import json

    image = pytestconfig.getoption("--strategy-sandbox-image")
    if not image:
        pytest.skip("requires real immutable sandbox image")
    root = tmp_path / "checkout"
    folder = root / "strategy_library/published/user"
    folder.mkdir(parents=True)
    source_path = folder / "strategy.py"
    source = (trust.ROOT / "strategy_library/builtin/offline_smoke.py").read_text(encoding="utf-8")
    source = "import os\nassert os.getuid() == 65534\n" + source.replace("from __future__ import annotations\n", "")
    source_path.write_text(source, encoding="utf-8", newline="\n")
    manifest = root / "deployment.json"
    manifest.write_text(json.dumps({"version": 1, "trusted_sources": []}), encoding="utf-8")
    monkeypatch.setattr(trust, "ROOT", root)
    monkeypatch.setattr(trust, "MANIFEST", manifest)
    monkeypatch.setenv("WEB_CODEX_SANDBOX_IMAGE", image)
    monkeypatch.setenv("WEB_BACKTEST_MEMORY_MB", "512")
    cfg = SimpleNamespace(
        strategy=SimpleNamespace(module=str(source_path)),
        portfolio=SimpleNamespace(engine="slot_broker"),
        run=SimpleNamespace(run_mode="curve"),
    )
    with trust.strategy_execution_port(cfg) as arguments:
        descriptor = arguments
        assert descriptor.strategy.__class__.__module__ == "strategies.isolation.adapter"
        assert descriptor.strategy._isolated_source_sha256 == hashlib.sha256(source.encode()).hexdigest()


@pytest.mark.external_evidence
@pytest.mark.parametrize("termination", ["parent_eof", "forced"])
def test_ordinary_library_worker_reclaims_real_sandbox_after_abrupt_exit(
    pytestconfig, monkeypatch, tmp_path, owned_library_run, termination
):
    import subprocess
    import sys
    import time
    from pathlib import Path

    from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
    from web.library.worker_contract import WorkerJob, WorkerSetup
    from web.library.worker_process import LibraryWorkerProcess

    image = pytestconfig.getoption("--strategy-sandbox-image")
    if not image:
        pytest.skip("requires real immutable sandbox image")
    owner, lease = owned_library_run
    binding = lease.worker_binding()
    root = tmp_path / "checkout"
    directory = root / "strategy_library/published/hang"
    directory.mkdir(parents=True)
    (directory / "strategy.py").write_text("while True: pass\n", encoding="utf-8")
    (directory / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20250102\nend_time = 20250331\n"
        "offset_days = 0\n[panel]\ndaily_fields =\n",
        encoding="utf-8",
    )
    manifest = root / "deployment.json"
    manifest.write_text(json.dumps({"version": 1, "trusted_sources": []}), encoding="utf-8")
    monkeypatch.setenv("WEB_CODEX_SANDBOX_IMAGE", image)
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", str(manifest))
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")
    monkeypatch.setenv("WEB_BACKTEST_WORKER_RESERVE_MB", "512")
    sample = tmp_path / "sample"
    materialize_offline_smoke_data(sample)
    script = (
        "from pathlib import Path; from web import strategy_execution_trust as trust; "
        f"trust.ROOT = Path({str(root)!r}); "
        "from web.library.worker import main; main()"
    )
    worker = object.__new__(LibraryWorkerProcess)
    worker.binding, worker.job_number, worker._closed = binding, 1, False
    worker.worker_id = "a" * 32
    worker.log = (tmp_path / "worker.log").open("wb")
    flags = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    with offline_smoke_environment(sample):
        worker.process = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-c", script],
            cwd=Path(__file__).resolve().parents[2],
            stdin=subprocess.PIPE,
            stdout=worker.log,
            stderr=worker.log,
            **flags,
        )
    names = lifecycle.library_sandbox_names(binding, worker.worker_id, 1)
    try:
        worker._send(WorkerSetup(binding, 512 * 1024**2, 1, directory.parent, worker_id=worker.worker_id))
        worker._send(WorkerJob(lease.task_id, 1, "hang", None, None, tmp_path / "result.json"))
        deadline = time.monotonic() + 45
        running = False
        while time.monotonic() < deadline and worker.process.poll() is None:
            probe = subprocess.run(
                ["docker", "ps", "--filter", "name=" + names[0], "--format", "{{.Names}}"],
                capture_output=True,
                text=True,
                check=True,
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if names[0] in probe.stdout.splitlines():
                running = True
                break
            time.sleep(0.1)
        assert running, (tmp_path / "worker.log").read_text(encoding="utf-8", errors="replace")
        assert owner.get(lease.task_id)["isolation_cleanup_pending"]
        if termination == "parent_eof":
            worker.process.stdin.close()
            worker.process.wait(timeout=30)
        else:
            worker.close(force=True)
        state = owner.get(lease.task_id)
        assert not state["isolation_cleanup_pending"] and not state["active_sandbox_names"]
        for name in names:
            probe = subprocess.run(
                ["docker", "ps", "--all", "--filter", "name=" + name, "--format", "{{.Names}}"],
                capture_output=True,
                text=True,
                check=True,
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            assert not probe.stdout.strip()
    finally:
        worker.close(force=True)
