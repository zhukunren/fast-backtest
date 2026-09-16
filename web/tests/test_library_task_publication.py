from __future__ import annotations

import sqlite3
from contextlib import nullcontext
from types import SimpleNamespace

import pandas as pd
import pytest

from tests_support.library_owners import library
from tests_support.run_result_factory import curve_result
from web import library_runtime_batch
from web.cache_generation import resolve_current_web_cache
from web.task_coordinator import SQLiteTaskStore, SharedProgressState


pytestmark = pytest.mark.integration


@pytest.mark.parametrize("outcome", ["completed", "failed", "raised"])
def test_replaced_batch_worker_cannot_publish_success_or_failure(
    tmp_path, monkeypatch, outcome,
):
    library_root = tmp_path / "library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n", encoding="utf-8",
    )
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda **kwargs: object())
    monkeypatch.setattr(library, "build_library_run_overrides", lambda *args, **kwargs: {})
    monkeypatch.setattr(library, "_read_benchmark_daily", lambda *args, **kwargs: None)
    path = tmp_path / "tasks.sqlite3"
    state = SharedProgressState(
        store=SQLiteTaskStore(path, lease_timeout_sec=30),
        state_key="backtest", current_key="current",
    )
    monkeypatch.setattr(state, "_start_heartbeat", lambda _lease: None)
    replacements = []
    persisted = []
    monkeypatch.setattr(library, "_persist_library_outputs", lambda *args, **kwargs: persisted.append(True))

    def execute(**kwargs):
        with sqlite3.connect(path) as connection:
            connection.execute(
                "UPDATE web_task_state SET updated_at = 1, "
                "payload_json = json_set(payload_json, '$.updated_at', 1)"
            )
        replacement = state.start_task(total=1, task_id="replacement")
        assert replacement is not None
        replacements.append(replacement)
        from web.library_cache_publication import _write_failure_cache

        _write_failure_cache(
            "demo", module="strategy.py", status="failed", error="replacement result",
            meta={"run_id": "replacement-result"},
        )
        if outcome == "raised":
            raise RuntimeError("old execution error")
        return SimpleNamespace(
            status=outcome, error="old failure" if outcome == "failed" else None,
            meta={"run_id": "old-result"},
            run_result=curve_result(
                run_id="old-result",
                equity_curve=pd.DataFrame({
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "sum_net_value": [1.0],
                }),
            ),
            outcome=None,
        )

    class ImmediateThread:
        def __init__(self, *, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(library, "execute_web_backtest", execute)
    monkeypatch.setattr(library_runtime_batch.threading, "Thread", ImmediateThread)
    try:
        assert library_runtime_batch.start_library_backtest_batch(
            ["demo"], list_library_fn=lambda: [{"name": "demo"}],
            preflight_fn=lambda *args, **kwargs: {
                "demo": {"start_time": "20240101", "end_time": "20240103"},
            },
            progress_state=state, batch_stock_basic_scope_fn=nullcontext,
            run_single_fn=library._run_single,
            publish_failure_fn=lambda *args, **kwargs: pytest.fail("stale worker published failure"),
            log_event_fn=lambda *args, **kwargs: None,
        )
        assert resolve_current_web_cache(strategy_dir).generation_id == "replacement-result"
        assert state.snapshot()["task_id"] == "replacement"
        assert persisted == []
    finally:
        for lease in replacements:
            lease.finish()
