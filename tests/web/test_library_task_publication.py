from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.artifacts import generation as artifact_generation
from tests_support.library_owners import library, patch_library
from tests_support.run_result_factory import curve_result, signal_artifacts
from web.cache.generation import (
    activate_web_cache_generation,
    list_web_cache_generations,
    read_web_cache_pointer_identity,
    read_web_cache_state,
    resolve_current_web_cache,
)
from web.library import cache_publication as library_cache_publication
from web.library import queue_runtime as library_queue_runtime
from web.library import runtime as library_runtime
from web.tasks.backtest_queue import WebBacktestQueue, WebWorkerSettings
from web.tasks.coordinator import SharedProgressState, SQLiteTaskStore, TaskOwnershipError
from web.tasks.lease import task_lease_scope

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("outcome", ["completed", "failed", "raised"])
def test_replaced_batch_worker_cannot_publish_success_or_failure(tmp_path, monkeypatch, outcome):
    library_root = tmp_path / "library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "get_config", lambda **kwargs: object())
    patch_library(monkeypatch, "build_library_run_overrides", lambda *args, **kwargs: {})
    patch_library(monkeypatch, "_read_benchmark_daily", lambda *args, **kwargs: None)
    path = tmp_path / "tasks.sqlite3"
    owner = WebBacktestQueue(SQLiteTaskStore(path, lease_timeout_sec=30))
    settings = WebWorkerSettings(workers=1)
    lease = owner.enqueue(["demo"], settings)
    lease.stop_heartbeat()
    replacements = []
    persisted = []
    patch_library(monkeypatch, "_persist_library_outputs", lambda *args, **kwargs: persisted.append(True))

    def execute(**kwargs):
        with sqlite3.connect(path) as connection:
            connection.execute(
                "UPDATE web_task_state SET updated_at = 1, payload_json = json_set(payload_json, '$.updated_at', 1)"
            )
        replacement = owner.enqueue(["demo"], settings)
        replacements.append(replacement)
        from web.library.cache_publication import _write_failure_cache

        with task_lease_scope(replacement):
            _write_failure_cache(
                "demo",
                module="strategy.py",
                status="failed",
                error="replacement result",
                meta={"run_id": "replacement-result"},
            )
        if outcome == "raised":
            raise RuntimeError("old execution error")
        return SimpleNamespace(
            status=outcome,
            error="old failure" if outcome == "failed" else None,
            meta={"run_id": "old-result"},
            run_result=curve_result(
                run_id="old-result",
                equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
            ),
            outcome=None,
        )

    class Worker:
        def __init__(self, *, slot, lease, **kwargs):
            self.slot = slot
            self.name = ""
            self.lease = SharedProgressState.attach_worker(lease.worker_binding())

        def submit(self, name, dates, window):
            self.name, self.dates, self.window = name, dates, window

        def poll(self, timeout):
            with task_lease_scope(self.lease):
                return library._run_single(self.name, date_overrides=self.dates, preflight_window=self.window)

        def close(self, **kwargs):
            pass

    patch_library(monkeypatch, "execute_web_backtest", execute)
    monkeypatch.setattr(library_queue_runtime, "available_memory_bytes", lambda: 32 * 1024**3)
    monkeypatch.setattr(library_queue_runtime, "available_commit_bytes", lambda: 32 * 1024**3)
    try:
        library_queue_runtime.run_queued_library_task(
            owner=owner,
            lease=lease,
            names=["demo"],
            dates={},
            windows={"demo": {"start_time": "20240101", "end_time": "20240103"}},
            settings=settings,
            worker_factory=Worker,
        )
        assert resolve_current_web_cache(strategy_dir).generation_id == "replacement-result"
        assert owner.latest_active()["task_id"] == replacements[0].task_id
        assert owner.get(lease.task_id)["status"] == "failed"
        assert persisted == []
        assert owner.slot_count() == 0
    finally:
        for lease in replacements:
            lease.cancel()


def test_sqlite_lease_renewal_failure_after_activation_keeps_successful_result(tmp_path, monkeypatch, caplog):
    library_root = tmp_path / "library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    patch_library(monkeypatch, "get_config", lambda **kwargs: object())
    patch_library(monkeypatch, "build_library_run_overrides", lambda *args, **kwargs: {})
    patch_library(monkeypatch, "_read_benchmark_daily", lambda *args, **kwargs: None)
    run_result = curve_result(
        run_id="completed-run",
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]}),
    )
    patch_library(
        monkeypatch,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed", error=None, meta={"run_id": "completed-run"}, run_result=run_result, outcome=None
        ),
    )
    store = SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=30)
    lease = WebBacktestQueue(store).enqueue(["demo"], WebWorkerSettings(workers=1))
    lease.stop_heartbeat()
    write_payload = store._write_payload
    injected = False

    def fail_renewal_after_publish(connection, row, payload, *, updated_at):
        nonlocal injected
        pointer = read_web_cache_pointer_identity(strategy_dir)
        if not injected and pointer is not None and pointer.generation_id == "completed-run":
            injected = True
            raise sqlite3.OperationalError("cannot renew task lease")
        return write_payload(connection, row, payload, updated_at=updated_at)

    monkeypatch.setattr(store, "_write_payload", fail_renewal_after_publish)
    try:
        with task_lease_scope(lease):
            result = library._run_single("demo", preflight_window={"start_time": "20240102", "end_time": "20240103"})
    finally:
        lease.cancel()

    assert injected
    assert result["status"] == "completed"
    assert resolve_current_web_cache(strategy_dir).generation_id == "completed-run"
    assert list_web_cache_generations(strategy_dir) == ("completed-run",)
    assert "Could not renew task lease after publication" in caplog.text


def test_stale_failure_fallback_keeps_replacement_cache(tmp_path, monkeypatch):
    library_root = tmp_path / "library"
    strategy_dir = library_root / "demo"
    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    original_publish = library_cache_publication._write_failure_cache
    original_publish("demo", module="", status="failed", error="previous attempt", meta={"run_id": "previous"})
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=30))
    settings = WebWorkerSettings()
    lease = owner.enqueue(["demo"], settings)
    lease.stop_heartbeat()
    replacements = []

    def fail_write(*args, **kwargs):
        raise OSError("old publication failed")

    def replace_during_fallback(*args, **kwargs):
        with owner.store.connection(write=True) as connection:
            connection.execute("UPDATE web_task_state SET updated_at = 1 WHERE task_id = ?", (lease.task_id,))
            connection.execute(
                "UPDATE web_task_state SET payload_json = json_set(payload_json, '$.updated_at', 1) WHERE task_id = ?",
                (lease.task_id,),
            )
        replacement = owner.enqueue(["demo"], settings)
        replacements.append(replacement)
        with task_lease_scope(replacement):
            original_publish("demo", module="", status="failed", error="new attempt", meta={"run_id": "new"})

    monkeypatch.setattr(library_cache_publication, "_write_failure_cache", fail_write)
    monkeypatch.setattr(library_runtime, "log_event", replace_during_fallback)
    try:
        with task_lease_scope(lease), pytest.raises(TaskOwnershipError):
            library_runtime.publish_library_failure("demo", error="old batch failure")
        assert resolve_current_web_cache(strategy_dir).generation_id == "new"
        assert list_web_cache_generations(strategy_dir) == ("new", "previous")
    finally:
        for replacement in replacements:
            replacement.cancel()


@pytest.mark.parametrize("activation", ["unchanged", "new_generation", "same_generation"])
def test_failure_fallback_only_hides_the_expected_current_pointer(tmp_path, monkeypatch, activation):
    library_root = tmp_path / "library"
    strategy_dir = library_root / "demo"
    patch_library(monkeypatch, "LIBRARY_ROOT", library_root)
    original_publish = library_cache_publication._write_failure_cache
    original_publish("demo", module="", status="failed", error="previous attempt", meta={"run_id": "previous"})

    def fail_write(*args, **kwargs):
        if activation == "new_generation":
            original_publish("demo", module="", status="failed", error="new attempt", meta={"run_id": "new"})
        elif activation == "same_generation":
            activate_web_cache_generation(strategy_dir, "previous")
        raise OSError("failure state unavailable")

    monkeypatch.setattr(library_cache_publication, "_write_failure_cache", fail_write)
    message = library_runtime.publish_library_failure("demo", error="batch failure")
    assert "failure state unavailable" in message
    if activation == "new_generation":
        assert resolve_current_web_cache(strategy_dir).generation_id == "new"
        assert list_web_cache_generations(strategy_dir) == ("new", "previous")
    elif activation == "same_generation":
        assert resolve_current_web_cache(strategy_dir).generation_id == "previous"
    else:
        assert read_web_cache_pointer_identity(strategy_dir) is None
        assert list_web_cache_generations(strategy_dir) == ("previous",)
        assert read_web_cache_state(strategy_dir, force_validate=True).latest_attempt["generation_id"] == "previous"


@pytest.mark.parametrize("cancel_before_activation", [False, True])
def test_prepare_library_files_outside_write_transaction(tmp_path, monkeypatch, cancel_before_activation):
    store = SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=30)
    owner = WebBacktestQueue(store)
    lease = owner.enqueue(["demo"], WebWorkerSettings())
    lease.stop_heartbeat()
    strategy_dir = tmp_path / "demo"
    cfg = SimpleNamespace(
        paths=SimpleNamespace(
            **{name: tmp_path / "output" / name for name in library_cache_publication._OUTPUT_PATH_NAMES}
        )
    )
    signal_path = cfg.paths.signal_data / "merged_signals.csv"
    frame = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]})
    result = curve_result(run_id="staged", equity_curve=frame, decision_artifacts=signal_artifacts(selected_df=frame))
    original_export = library_cache_publication._export_cache
    original_prepare_outputs = library_cache_publication._persist_library_outputs
    original_install = library_cache_publication.install_prepared_web_cache
    original_hash = artifact_generation._hash_file

    def write_probe():
        with sqlite3.connect(store.path, timeout=0) as connection:
            connection.execute("BEGIN IMMEDIATE")

    def stage_outputs(*args, **kwargs):
        write_probe()
        assert not signal_path.exists()
        return original_prepare_outputs(*args, **kwargs)

    def export(*args, **kwargs):
        write_probe()
        assert not signal_path.exists()
        assert read_web_cache_pointer_identity(strategy_dir) is None
        if cancel_before_activation:
            lease.cancel()
        return original_export(*args, **kwargs)

    def install(prepared):
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            write_probe()
        assert signal_path.is_file()
        return original_install(prepared)

    def hash_artifact(path):
        write_probe()
        return original_hash(path)

    monkeypatch.setattr(library_cache_publication, "_persist_library_outputs", stage_outputs)
    monkeypatch.setattr(library_cache_publication, "_export_cache", export)
    monkeypatch.setattr(library_cache_publication, "_build_benchmark_curves", lambda payload: {})
    monkeypatch.setattr(library_cache_publication, "install_prepared_web_cache", install)
    monkeypatch.setattr(artifact_generation, "_hash_file", hash_artifact)
    monkeypatch.setattr(
        "backtest.reporting.artifact_outputs.build_benchmark_curves_from_net_value_payload", lambda *args, **kwargs: {}
    )
    try:
        with task_lease_scope(lease):
            if cancel_before_activation:
                with pytest.raises(TaskOwnershipError):
                    library_cache_publication._publish_cache(
                        result, {"status": "completed"}, strategy_dir, output_cfg=cfg
                    )
            else:
                library_cache_publication._publish_cache(result, {"status": "completed"}, strategy_dir, output_cfg=cfg)
        if cancel_before_activation:
            assert not signal_path.exists()
            assert list_web_cache_generations(strategy_dir) == ()
        else:
            assert signal_path.is_file()
            assert resolve_current_web_cache(strategy_dir, force_validate=True).generation_id == "staged"
    finally:
        if owner.get(lease.task_id)["running"]:
            lease.cancel()
