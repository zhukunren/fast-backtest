from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import sys
import threading
import time

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.results import PortfolioArtifacts, PortfolioRunResult
import web.backtest_runner as backtest_runner
import web.execution as web_execution
import web.library as library


pytestmark = pytest.mark.integration


def _snapshot_backtest_progress() -> dict:
    return backtest_runner.get_progress()


def test_library_run_single_exports_web_run_on_success(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "LIBRARY_ROOT", tmp_path / "output" / "library")
    strategy_dir = library.LIBRARY_ROOT / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategies.builtin.breakout_20\n",
        encoding="utf-8",
    )

    fake_artifacts = PortfolioArtifacts()
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    fake_result = PortfolioRunResult(
        mode="curve",
        data=merged_df,
        final_net_value=1.1,
        max_drawdown=0.05,
        actual_segment_trade_count=3,
        actual_segment_win_rate=0.6,
        artifacts=fake_artifacts,
    )
    fake_outcome = SimpleNamespace(
        result=fake_result,
        ctx=SimpleNamespace(run_id="library_run", meta={"extra": {"status": "completed"}}),
    )
    export_calls: list[tuple[str, object]] = []

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda cfg, overrides, raw_print=None, print_summary=False: fake_outcome)
    monkeypatch.setattr(web_execution, "export_run", lambda run_id, artifacts=None, run_result=None: export_calls.append((run_id, run_result or artifacts)))
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "build_library_run_overrides", lambda strat_cfg, output_root: {})
    monkeypatch.setattr(library, "_export_cache", lambda artifacts, meta, cache_dir: None)

    result = library._run_single("demo")

    assert result["status"] == "completed"
    assert export_calls == [("library_run", fake_result)]


def test_backtest_runner_exports_web_run_on_success(tmp_path, monkeypatch):
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    fake_result = PortfolioRunResult(
        mode="curve",
        data=merged_df,
        final_net_value=1.1,
        max_drawdown=0.03,
        actual_segment_trade_count=2,
        actual_segment_win_rate=0.5,
        artifacts=PortfolioArtifacts(),
    )

    monkeypatch.setattr(
        backtest_runner,
        "get_config",
        lambda reload=True: SimpleNamespace(run=SimpleNamespace(fast_pipeline=True)),
    )
    monkeypatch.setattr(backtest_runner, "build_batch_run_overrides", lambda module, output_root, fast_pipeline: {})
    monkeypatch.setattr(backtest_runner, "execute_web_backtest", lambda **kwargs: SimpleNamespace(
        status="completed",
        error=None,
        run_result=fake_result,
        merged_df=merged_df,
    ))

    result = backtest_runner._run_single_strategy("strategies.builtin.breakout_20", tmp_path)

    assert result["status"] == "completed"
    assert result["final_net_value"] == 1.1


def test_backtest_runner_fails_fast_when_run_result_lacks_artifacts(tmp_path, monkeypatch):
    fake_result = PortfolioRunResult(
        mode="curve",
        data=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]}),
        final_net_value=1.1,
        max_drawdown=0.03,
        actual_segment_trade_count=2,
        actual_segment_win_rate=0.5,
        artifacts=None,
    )
    monkeypatch.setattr(
        backtest_runner,
        "get_config",
        lambda reload=True: SimpleNamespace(run=SimpleNamespace(fast_pipeline=True)),
    )
    monkeypatch.setattr(backtest_runner, "build_batch_run_overrides", lambda module, output_root, fast_pipeline: {})
    monkeypatch.setattr(backtest_runner, "execute_web_backtest", lambda **kwargs: SimpleNamespace(
        status="failed",
        error="需要显式 PortfolioArtifacts：请传入 artifacts，或传入带 artifacts 的 run_result。",
        run_result=None,
        merged_df=None,
    ))

    result = backtest_runner._run_single_strategy("strategies.builtin.breakout_20", tmp_path)

    assert result["status"] == "failed"
    assert "PortfolioArtifacts" in str(result["error"])


def test_backtest_runner_exception_keeps_failed_payload_shape(tmp_path, monkeypatch):
    monkeypatch.setattr(
        backtest_runner,
        "get_config",
        lambda reload=True: SimpleNamespace(run=SimpleNamespace(fast_pipeline=True)),
    )
    monkeypatch.setattr(backtest_runner, "build_batch_run_overrides", lambda module, output_root, fast_pipeline: {})
    monkeypatch.setattr(
        backtest_runner,
        "execute_web_backtest",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("runner boom")),
    )

    result = backtest_runner._run_single_strategy("strategies.builtin.breakout_20", tmp_path)

    assert result["status"] == "failed"
    assert result["short_name"] == "breakout_20"
    assert result["cum_return"] is None
    assert result["final_net_value"] is None
    assert result["error"] == "runner boom"


def test_library_run_single_missing_module_keeps_failed_payload_shape(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "LIBRARY_ROOT", tmp_path / "output" / "library")
    strategy_dir = library.LIBRARY_ROOT / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = \n", encoding="utf-8")

    result = library._run_single("demo")

    assert result == {
        "name": "demo",
        "module": "",
        "status": "failed",
        "duration_sec": 0.0,
        "error": "config.ini missing strategy.module",
    }


def test_start_backtest_rejects_concurrent_requests(monkeypatch) -> None:
    release = threading.Event()
    original_progress = _snapshot_backtest_progress()

    def fake_run_single_strategy(module: str, output_root: Path) -> dict[str, object]:
        release.wait(timeout=2)
        return {
            "module": module,
            "short_name": module.split(".")[-1],
            "status": "completed",
            "duration_sec": 0.0,
            "error": "",
            "cum_return": None,
            "max_drawdown": None,
            "final_net_value": None,
            "trade_count": None,
            "win_rate": None,
        }

    monkeypatch.setattr(backtest_runner, "_run_single_strategy", fake_run_single_strategy)
    backtest_runner.reset_progress_state()

    barrier = threading.Barrier(3)
    results: list[bool] = []

    def worker() -> None:
        barrier.wait()
        results.append(backtest_runner.start_backtest(["strategies.builtin.demo"]))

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
        while backtest_runner.is_running() and time.time() < deadline:
            time.sleep(0.01)
        backtest_runner._progress_state.replace(original_progress)


def test_backtest_runner_get_progress_returns_detached_results_snapshot() -> None:
    original_progress = _snapshot_backtest_progress()
    try:
        progress = backtest_runner._empty_progress()
        progress["results"].append({"module": "strategies.builtin.demo", "status": "completed"})
        backtest_runner._progress_state.replace(progress)

        snapshot = backtest_runner.get_progress()
        snapshot["results"].append({"module": "other", "status": "failed"})
        snapshot["results"][0]["status"] = "mutated"

        assert backtest_runner.get_progress()["results"] == [
            {"module": "strategies.builtin.demo", "status": "completed"}
        ]
    finally:
        backtest_runner._progress_state.replace(original_progress)


def test_backtest_runner_reset_progress_state_clears_progress() -> None:
    original_progress = _snapshot_backtest_progress()
    try:
        progress = backtest_runner._empty_progress()
        progress.update(
            {
                "running": True,
                "total": 1,
                "completed": 1,
                "current_module": "strategies.builtin.demo",
                "results": [{"module": "strategies.builtin.demo"}],
                "error": "boom",
            }
        )
        backtest_runner._progress_state.replace(progress)

        snapshot = backtest_runner.reset_progress_state()
        snapshot["results"].append({"module": "mutated"})

        assert backtest_runner.get_progress() == backtest_runner._empty_progress()
        assert snapshot["running"] is False
        assert snapshot["results"] == [{"module": "mutated"}]
    finally:
        backtest_runner._progress_state.replace(original_progress)


def test_start_backtest_resets_progress_when_worker_thread_fails_to_start(monkeypatch) -> None:
    original_progress = _snapshot_backtest_progress()

    def boom(self) -> None:
        raise RuntimeError("thread start failed")

    monkeypatch.setattr(threading.Thread, "start", boom)

    try:
        with pytest.raises(RuntimeError, match="thread start failed"):
            backtest_runner.start_backtest(["strategies.builtin.demo"])

        assert backtest_runner.get_progress() == backtest_runner._empty_progress()
    finally:
        backtest_runner._progress_state.replace(original_progress)
