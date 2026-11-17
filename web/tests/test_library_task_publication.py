from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pandas as pd
import pytest

from tests_support.library_owners import library, patch_library
from tests_support.run_result_factory import curve_result
from web import library_queue_runtime
from web.backtest_queue import WebBacktestQueue, WebWorkerSettings
from web.cache_generation import resolve_current_web_cache
from web.task_coordinator import SharedProgressState, SQLiteTaskStore
from web.task_lease import task_lease_scope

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
        from web.library_cache_publication import _write_failure_cache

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
        assert owner.latest(active_only=True)["task_id"] == replacements[0].task_id
        assert owner.get(lease.task_id)["status"] == "failed"
        assert persisted == []
        assert owner.slot_count() == 0
    finally:
        for lease in replacements:
            lease.cancel()
