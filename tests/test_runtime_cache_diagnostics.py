from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from app.session_metadata import write_completed_metadata
from backtest.results import PortfolioRunResult
from core.caching.price_data_cache import PriceDataCache
from core.caching.runtime_cache import create_runtime_cache


def _write_price_csv(path: Path) -> None:
    pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 11.0],
            "high": [10.5, 11.5],
            "low": [9.5, 10.5],
            "close": [10.2, 11.2],
            "volume": [1000.0, 1100.0],
            "direction": ["", ""],
        }
    ).to_csv(path, index=False)


def test_price_cache_updates_runtime_cache_diagnostics(tmp_path: Path) -> None:
    _write_price_csv(tmp_path / "AAA.SZ_data.csv")
    runtime_cache = create_runtime_cache()
    cfg = SimpleNamespace(paths=SimpleNamespace(stock_data=tmp_path))
    cache = PriceDataCache(cfg=cfg, runtime_cache=runtime_cache, use_runtime_cache=True)

    first = cache.get("AAA.SZ")
    second = cache.get("AAA.SZ")

    assert first is not None
    assert second is not None
    snapshot = runtime_cache.diagnostics_snapshot()
    price_cache = snapshot["price_cache"]
    assert price_cache["misses"] == 1
    assert price_cache["disk_reads"] == 1
    assert price_cache["hits"] == 1
    assert price_cache["runtime_hits"] == 1
    assert snapshot["price_frames"]["stock_data_dict"] == 1


def test_completed_metadata_includes_runtime_cache_diagnostics(tmp_path: Path) -> None:
    runtime_cache = create_runtime_cache()
    runtime_cache.diagnostics.price_cache.record_miss("disk_read")
    runtime_cache.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame({"trade_date": []})
    ctx = SimpleNamespace(
        meta={"extra": {"status": "running"}},
        run_meta_dir=tmp_path,
        run_id="diag_run",
        start_ts=time.time() - 1.0,
        runtime_cache=runtime_cache,
    )
    result = PortfolioRunResult(mode="curve", data=pd.DataFrame())

    write_completed_metadata(ctx, result=result)

    payload = json.loads((tmp_path / "diag_run.json").read_text(encoding="utf-8"))
    runtime_payload = payload["extra"]["runtime_cache"]
    assert runtime_payload["price_cache"]["misses"] == 1
    assert runtime_payload["price_cache"]["disk_reads"] == 1
    assert runtime_payload["price_frames"]["stock_data_dict"] == 1


def test_completed_metadata_includes_run_event_summary_when_enabled(tmp_path: Path) -> None:
    from core.run_events import JsonlRunEventLogger

    event_logger = JsonlRunEventLogger(
        path=tmp_path / "events.jsonl",
        run_id="events_run",
        enabled=True,
    )
    event_logger.emit("run_start", status="starting")
    event_logger.emit("run_complete", status="completed")
    ctx = SimpleNamespace(
        meta={"extra": {"status": "running"}},
        run_meta_dir=tmp_path,
        run_id="events_run",
        start_ts=time.time() - 1.0,
        runtime_cache=create_runtime_cache(),
        event_logger=event_logger,
    )
    result = PortfolioRunResult(mode="curve", data=pd.DataFrame())

    write_completed_metadata(ctx, result=result)

    payload = json.loads((tmp_path / "events_run.json").read_text(encoding="utf-8"))
    events_payload = payload["extra"]["run_events"]
    assert events_payload["summary"]["event_count"] == 2
    assert events_payload["summary"]["status"] == "completed"
