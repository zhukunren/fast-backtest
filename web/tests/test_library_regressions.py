from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.results import PortfolioArtifacts, PortfolioStageResult
from config import apply_config_overrides, get_config
import web.library as library
from web.exporter import require_explicit_artifacts
from web.run_config import build_library_run_overrides


pytestmark = pytest.mark.integration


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
    artifacts = PortfolioArtifacts(
        stage=PortfolioStageResult(
            return_date_with_returns_dict={
                "df_2_1_with_returns": pd.DataFrame({
                    "trade_date": ["2024-01-03", "2024-01-02"],
                    "stock_code": ["300002.SZ", "300001.SZ"],
                    "direction": ["", "buy"],
                    "net_value": [1.1, 1.0],
                })
            }
        ),
    )

    library._export_daily_holdings(artifacts, tmp_path)

    payload = json.loads((tmp_path / "daily_holdings.json").read_text(encoding="utf-8"))
    assert list(payload) == ["2024-01-02", "2024-01-03"]
    assert payload["2024-01-02"] == [{
        "slot": "2-1",
        "code": "300001.SZ",
        "dir": "buy",
        "close": None,
        "nv": 1.0,
    }]


def test_build_library_run_overrides_applies_web_safe_defaults(tmp_path):
    overrides = build_library_run_overrides(
        {
            "strategy.module": "strategies.builtin.breakout_20",
            "run.fast_pipeline": "0",
            "backtest.universe_prefixes": "300,301",
        },
        output_root=tmp_path,
    )

    assert overrides["strategy.module"] == "strategies.builtin.breakout_20"
    assert overrides["run.fast_pipeline"] == "0"
    assert overrides["run.quiet"] is True
    assert overrides["run.plot_net_value"] is False
    assert overrides["run.clear_outputs"] is False
    assert overrides["paths.signal_data"] == tmp_path / "signal_data"


def test_apply_config_overrides_supports_library_style_values(tmp_path):
    cfg = get_config(reload=True)
    new_cfg = apply_config_overrides(
        cfg,
        {
            "backtest.universe_prefixes": "300,301",
            "run.quiet": True,
            "paths.signal_data": tmp_path / "signal_data",
        },
    )

    assert new_cfg.backtest.universe_prefixes == ("300", "301")
    assert new_cfg.run.quiet is True
    assert new_cfg.paths.signal_data == tmp_path / "signal_data"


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


def test_get_progress_returns_detached_results_snapshot() -> None:
    original_progress = _snapshot_progress()
    try:
        with library._lock:
            library._progress = library._empty_progress()
            library._progress["results"].append({"name": "demo", "status": "completed"})

        snapshot = library.get_progress()
        snapshot["results"].append({"name": "other", "status": "failed"})
        snapshot["results"][0]["status"] = "mutated"

        with library._lock:
            assert library._progress["results"] == [{"name": "demo", "status": "completed"}]
    finally:
        with library._lock:
            library._progress = original_progress


def test_start_library_backtest_resets_progress_when_worker_thread_fails_to_start(monkeypatch) -> None:
    original_progress = _snapshot_progress()

    def boom(self) -> None:
        raise RuntimeError("thread start failed")

    monkeypatch.setattr(threading.Thread, "start", boom)

    try:
        with pytest.raises(RuntimeError, match="thread start failed"):
            library.start_library_backtest(["demo"])

        with library._lock:
            assert library._progress == library._empty_progress()
    finally:
        with library._lock:
            library._progress = original_progress


def test_library_require_artifacts_rejects_missing_input() -> None:
    try:
        require_explicit_artifacts()
    except ValueError as exc:
        assert "PortfolioArtifacts" in str(exc)
    else:
        raise AssertionError("missing artifacts should fail fast")
