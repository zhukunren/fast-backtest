from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import web.library as library


def _snapshot_progress() -> dict:
    with library._lock:
        snapshot = dict(library._progress)
        snapshot["results"] = list(library._progress["results"])
        return snapshot


def test_sort_library_entries_treats_zero_return_as_real_value():
    entries = [
        {"name": "zero", "status": "completed", "cum_return": 0.0, "family": "builtin"},
        {"name": "neg", "status": "completed", "cum_return": -0.1, "family": "builtin"},
        {"name": "pos", "status": "completed", "cum_return": 0.2, "family": "builtin"},
    ]

    sorted_entries = library._sort_library_entries(entries)

    assert [item["name"] for item in sorted_entries] == ["pos", "zero", "neg"]
    assert [item["rank"] for item in sorted_entries] == [1, 2, 3]


def test_export_daily_holdings_tolerates_missing_optional_columns(tmp_path):
    class Portfolio:
        pass

    class Store:
        pass

    store = Store()
    store.portfolio = Portfolio()
    store.portfolio.return_date_with_returns_dict = {
        "df_2_1_with_returns": pd.DataFrame({
            "trade_date": ["2024-01-03", "2024-01-02"],
            "stock_code": ["300002.SZ", "300001.SZ"],
            "direction": ["", "buy"],
            "net_value": [1.1, 1.0],
        })
    }

    library._export_daily_holdings(store, tmp_path)

    payload = json.loads((tmp_path / "daily_holdings.json").read_text(encoding="utf-8"))
    assert list(payload) == ["2024-01-02", "2024-01-03"]
    assert payload["2024-01-02"] == [{
        "slot": "2-1",
        "code": "300001.SZ",
        "dir": "buy",
        "close": None,
        "nv": 1.0,
    }]


def test_set_env_from_config_restores_original_value_when_overridden_twice(monkeypatch):
    monkeypatch.setenv("FAST_PIPELINE", "orig")

    saved: dict[str, str | None] = {}
    library._save_env_override(saved, "FAST_PIPELINE", "1")
    library._set_env_from_config({"run.fast_pipeline": "0"}, saved=saved)
    library._restore_env(saved)

    assert os.environ["FAST_PIPELINE"] == "orig"


def test_apply_web_run_env_defaults_disables_plot_window(monkeypatch):
    monkeypatch.setenv("RUN_QUIET", "outer-quiet")
    monkeypatch.setenv("FAST_PIPELINE", "outer-fast")
    monkeypatch.setenv("PLOT_NET_VALUE", "1")

    saved: dict[str, str | None] = {}
    library._apply_web_run_env_defaults(saved, {})

    assert os.environ["RUN_QUIET"] == "1"
    assert os.environ["FAST_PIPELINE"] == "1"
    assert os.environ["PLOT_NET_VALUE"] == "0"

    library._restore_env(saved)

    assert os.environ["RUN_QUIET"] == "outer-quiet"
    assert os.environ["FAST_PIPELINE"] == "outer-fast"
    assert os.environ["PLOT_NET_VALUE"] == "1"


def test_start_library_backtest_rejects_concurrent_requests(monkeypatch):
    release = threading.Event()
    original_progress = _snapshot_progress()

    def fake_run_single(name: str) -> dict[str, object]:
        release.wait(timeout=2)
        return {"name": name, "status": "completed", "duration_sec": 0.0}

    monkeypatch.setattr(library, "_run_single", fake_run_single)
    with library._lock:
        library._progress = library._empty_progress()

    barrier = threading.Barrier(3)
    results: list[bool] = []

    def worker() -> None:
        barrier.wait()
        results.append(library.start_library_backtest(["demo"]))

    threads = [threading.Thread(target=worker) for _ in range(2)]

    try:
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join()

        assert sorted(results) == [False, True]
    finally:
        release.set()
        deadline = time.time() + 2
        while library.is_running() and time.time() < deadline:
            time.sleep(0.01)
        with library._lock:
            library._progress = original_progress
