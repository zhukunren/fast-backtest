from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import sys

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
