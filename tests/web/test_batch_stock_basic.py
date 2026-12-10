from __future__ import annotations

import queue
import threading
from contextlib import contextmanager
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.runners import batch_support as engine_batch_support
from core.exceptions import DataSourceError
from web.library import cache_publication as library_cache_publication
from web.library import metadata as library_metadata
from web.library import runtime as library_runtime
from web.library import worker as library_worker
from web.library.worker_contract import WorkerJob, WorkerResult, WorkerSetup, WorkerShutdown, parse_message
from web.operations.stock_basic import batch_stock_basic_scope
from web.tasks.backtest_queue import WebBacktestQueue, WebWorkerSettings
from web.tasks.progress import SQLiteTaskStore


@pytest.fixture
def resident_worker(monkeypatch, tmp_path):
    import app.runtime_host
    import config

    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=30))
    lease = owner.enqueue(["alpha", "beta"], WebWorkerSettings())
    commands = queue.Queue()
    commands.put(WorkerSetup(lease.worker_binding(), 2 * 1024**3, 1, tmp_path))
    paths = [tmp_path / f"{name}.json" for name in ("alpha", "beta")]
    for index, path in enumerate(paths, 1):
        commands.put(WorkerJob(lease.task_id, index, path.stem, None, None, path))
    commands.put(WorkerShutdown(lease.task_id))
    monkeypatch.setattr(library_worker, "queue", SimpleNamespace(Queue=lambda **kwargs: commands))
    monkeypatch.setattr(
        library_worker,
        "threading",
        SimpleNamespace(Event=threading.Event, Thread=lambda **kwargs: SimpleNamespace(start=lambda: None)),
    )
    for module in (library_metadata, library_runtime, library_cache_publication):
        monkeypatch.setattr(module, "LIBRARY_ROOT", tmp_path)
    monkeypatch.setattr(config, "get_config", lambda **kwargs: object())
    closed = []
    host = SimpleNamespace(close=lambda: closed.append(True), execution_cache=SimpleNamespace(stats=dict))
    monkeypatch.setattr(app.runtime_host, "RuntimeHost", lambda **kwargs: host)
    try:
        yield paths
    finally:
        lease.cancel()
        assert closed == [True]


def test_batch_scope_reuses_one_source_read_and_returns_isolated_frames(monkeypatch) -> None:
    calls: list[object] = []
    source_frame = pd.DataFrame({"stock_code": ["300001.SZ", "688001.SH"], "stock_name": ["Alpha", "Beta"]})

    def fake_get_all_stocks(*, cfg, config_loader=None):
        calls.append(cfg)
        return source_frame

    monkeypatch.setattr(engine_batch_support, "get_all_stocks", fake_get_all_stocks)
    first_cfg = object()
    second_cfg = object()

    with batch_stock_basic_scope() as cache:
        first = engine_batch_support.get_all_stocks(cfg=first_cfg)
        first.loc[0, "stock_name"] = "mutated"
        second = engine_batch_support.get_all_stocks(cfg=second_cfg)

        assert second.loc[0, "stock_name"] == "Alpha"
        assert cache.stats().to_dict() == {"source_reads": 1, "cache_hits": 1, "rows": 2, "error": None}

    assert calls == [first_cfg]
    assert engine_batch_support.get_all_stocks is fake_get_all_stocks


def test_batch_scope_caches_source_failure_without_retrying_source_read(monkeypatch) -> None:
    calls: list[object] = []

    def fake_get_all_stocks(*, cfg, config_loader=None):
        calls.append(cfg)
        raise DataSourceError("Tushare stock_basic 获取失败: official service unavailable")

    monkeypatch.setattr(engine_batch_support, "get_all_stocks", fake_get_all_stocks)
    first_cfg = object()
    second_cfg = object()

    with batch_stock_basic_scope() as cache:
        with pytest.raises(DataSourceError, match="official service unavailable"):
            engine_batch_support.get_all_stocks(cfg=first_cfg)
        with pytest.raises(DataSourceError, match="official service unavailable"):
            engine_batch_support.get_all_stocks(cfg=second_cfg)

        assert cache.stats().to_dict() == {
            "source_reads": 1,
            "cache_hits": 1,
            "rows": None,
            "error": "Tushare stock_basic 获取失败: official service unavailable",
        }

    assert calls == [first_cfg]
    assert engine_batch_support.get_all_stocks is fake_get_all_stocks


def test_library_worker_reuses_stock_basic_across_strategies(monkeypatch, resident_worker) -> None:
    calls = []
    observed = []

    def fake_get_all_stocks(*, cfg, config_loader=None):
        calls.append(cfg)
        return pd.DataFrame({"stock_code": ["300001.SZ"], "stock_name": ["Alpha"]})

    def run_strategy(name, **kwargs):
        frame = engine_batch_support.get_all_stocks(cfg=kwargs["base_cfg"])
        observed.append((name, len(frame)))
        return {"name": name, "status": "completed", "duration_sec": 0.0}

    monkeypatch.setattr(engine_batch_support, "get_all_stocks", fake_get_all_stocks)
    monkeypatch.setattr(library_runtime, "run_library_strategy", run_strategy)
    library_worker.main()
    results = [WorkerResult.from_payload(parse_message(path.read_text(encoding="utf-8"))) for path in resident_worker]
    assert observed == [("alpha", 1), ("beta", 1)]
    assert [result.status for result in results] == ["completed", "completed"]
    assert results[-1].worker["stock_basic_cache"] == {"source_reads": 1, "cache_hits": 1, "rows": 1, "error": None}
    assert len(calls) == 1
    assert engine_batch_support.get_all_stocks is fake_get_all_stocks


def test_library_worker_fails_before_any_job_when_batch_scope_cannot_start(monkeypatch, resident_worker) -> None:
    import web.operations.stock_basic

    @contextmanager
    def failing_scope():
        raise RuntimeError("stock_basic cache setup failed")
        yield

    monkeypatch.setattr(web.operations.stock_basic, "batch_stock_basic_scope", failing_scope)
    monkeypatch.setattr(library_runtime, "run_library_strategy", lambda *args, **kwargs: pytest.fail("job ran"))
    with pytest.raises(RuntimeError, match="stock_basic cache setup failed"):
        library_worker.main()
    assert all(not path.exists() for path in resident_worker)
