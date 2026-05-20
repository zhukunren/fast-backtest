from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.results import PortfolioArtifacts, PortfolioStageResult, SignalArtifacts
from ai.backtest_executor import BacktestExecutor
from backtest.results import PortfolioRunResult
from config import apply_config_overrides, get_config
from tests_support.v2_runtime_smoke import offline_runtime_env


pytestmark = pytest.mark.integration


def test_backtest_executor_exposes_run_result_and_diagnostics(monkeypatch, tmp_path: Path):
    cfg = SimpleNamespace(
        diagnostics=SimpleNamespace(
            enabled=True,
            multi_start_enabled=False,
            multi_start_step_days=20,
            multi_start_window_days=250,
            multi_start_max_starts=8,
            robust_lambda=0.5,
            robust_gamma=1.0,
        )
    )

    monkeypatch.setattr("ai.backtest_executor.validate_strategy_path_security", lambda path: None)
    monkeypatch.setattr("ai.backtest_executor.get_config", lambda: cfg)

    def fake_run_backtest_session_with_overrides(base_cfg, overrides, **kwargs):
        merged_df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "sum_net_value": [1.0, 1.1, 1.2],
            }
        )
        run_result = PortfolioRunResult(
            mode="curve",
            data=merged_df,
            artifacts=PortfolioArtifacts(
                signals=SignalArtifacts(
                    backtest_summary_df=pd.DataFrame({"交易笔数": [4]}),
                ),
                stage=PortfolioStageResult(
                    return_date_with_returns_dict={
                        "slot_01": pd.DataFrame(
                            {
                                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                                "net_value": [1.0, 1.1, 1.2],
                            }
                        )
                    },
                    trade_segments_df=pd.DataFrame(
                        {
                            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ", "CCC.SZ"],
                            "盈亏": [0.10, 0.05, -0.02, 0.03],
                        }
                    ),
                ),
            ),
            signal_stock_count=3,
            duration_sec=0.12,
        )
        return SimpleNamespace(
            result=run_result,
            ctx=SimpleNamespace(
                cfg=base_cfg,
                meta={"extra": {"status": "completed"}},
            ),
        )

    monkeypatch.setattr(
        "ai.backtest_executor.run_backtest_session_with_overrides",
        fake_run_backtest_session_with_overrides,
    )

    executor = BacktestExecutor()
    merged_df = executor.run(tmp_path / "demo_strategy.py", "20240102", "20240104")

    assert list(merged_df["sum_net_value"]) == [1.0, 1.1, 1.2]
    assert executor.get_run_result() is not None
    assert executor.get_summary_df() is not None
    diagnostics = executor.get_diagnostic_report()
    assert diagnostics is not None
    assert diagnostics["window"]["start_time"] == "20240102"
    assert float(diagnostics["metrics"]["cum_return"]) > 0
    assert int(diagnostics["trade_diagnostics"]["trade_count"]) == 4


def test_backtest_executor_summary_prefers_explicit_assess_result() -> None:
    executor = BacktestExecutor()
    summary_df = pd.DataFrame({"交易笔数": [7]})
    executor._run_result = PortfolioRunResult(mode="assess", data=summary_df)

    out = executor.get_summary_df()

    assert out is not None
    assert int(out.loc[0, "交易笔数"]) == 7
    assert out is not summary_df


def test_backtest_executor_summary_prefers_artifacts_backtest_summary() -> None:
    executor = BacktestExecutor()
    summary_df = pd.DataFrame({"交易笔数": [5]})
    executor._run_result = PortfolioRunResult(
        mode="curve",
        data=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        artifacts=PortfolioArtifacts(
            signals=SignalArtifacts(backtest_summary_df=summary_df),
        ),
    )

    out = executor.get_summary_df()

    assert out is not None
    assert int(out.loc[0, "交易笔数"]) == 5
    assert out is not summary_df


def test_backtest_executor_surfaces_meta_reason_when_session_returns_none(monkeypatch, tmp_path: Path) -> None:
    cfg = SimpleNamespace(diagnostics=SimpleNamespace(enabled=False, multi_start_enabled=False))

    monkeypatch.setattr("ai.backtest_executor.validate_strategy_path_security", lambda path: None)
    monkeypatch.setattr("ai.backtest_executor.get_config", lambda: cfg)
    monkeypatch.setattr(
        "ai.backtest_executor.run_backtest_session_with_overrides",
        lambda *args, **kwargs: SimpleNamespace(
            result=None,
            ctx=SimpleNamespace(meta={"extra": {"reason": "config_validation: missing strategy.module"}}),
        ),
    )

    executor = BacktestExecutor()

    with pytest.raises(RuntimeError, match="config_validation: missing strategy\\.module"):
        executor.run(tmp_path / "demo_strategy.py", "20240102", "20240104")


def test_backtest_executor_multi_start_uses_shared_report_kwargs(monkeypatch, tmp_path: Path) -> None:
    cfg = SimpleNamespace(
        diagnostics=SimpleNamespace(
            enabled=True,
            multi_start_enabled=True,
            multi_start_step_days="12",
            multi_start_window_days="160",
            multi_start_max_starts="5",
            robust_lambda="0.3",
            robust_gamma="1.4",
        )
    )
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 1.1],
        }
    )
    run_result = PortfolioRunResult(mode="curve", data=merged_df)
    outcome = SimpleNamespace(
        result=run_result,
        ctx=SimpleNamespace(cfg=cfg, meta={"extra": {"status": "completed"}}),
    )
    captured: dict[str, object] = {}

    monkeypatch.setattr("ai.backtest_executor.validate_strategy_path_security", lambda path: None)
    monkeypatch.setattr("ai.backtest_executor.get_config", lambda: cfg)
    monkeypatch.setattr("ai.backtest_executor.run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)

    def _fake_build_backtest_diagnostic_report(**kwargs):
        captured.update(kwargs)
        return {"metrics": {"cum_return": 0.1}}

    monkeypatch.setattr("ai.backtest_executor.build_backtest_diagnostic_report", _fake_build_backtest_diagnostic_report)

    executor = BacktestExecutor()
    executor.run(tmp_path / "demo_strategy.py", "20240102", "20240104")

    assert captured["multi_start_enabled"] is True
    assert captured["multi_start_step_days"] == 12
    assert captured["multi_start_window_days"] == 160
    assert captured["multi_start_max_starts"] == 5
    assert captured["robust_lambda"] == 0.3
    assert captured["robust_gamma"] == 1.4
    assert callable(captured["multi_start_runner"])


def test_backtest_executor_v2_opt_in_reaches_shared_session_selector(monkeypatch, tmp_path: Path) -> None:
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "run.engine": "v2",
            "diagnostics.enabled": "0",
            "diagnostics.multi_start_enabled": "0",
        },
    )
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 1.1],
        }
    )
    run_result = PortfolioRunResult.from_data(mode="curve", data=merged_df)
    captured: dict[str, object] = {}

    monkeypatch.setattr("ai.backtest_executor.validate_strategy_path_security", lambda path: None)
    monkeypatch.setattr("ai.backtest_executor.get_config", lambda: cfg)

    def _fake_session(base_cfg, overrides, **kwargs):
        captured["engine"] = base_cfg.run.engine
        captured["overrides"] = dict(overrides)
        captured["print_summary"] = kwargs["print_summary"]
        return SimpleNamespace(
            result=run_result,
            ctx=SimpleNamespace(cfg=base_cfg, meta={"extra": {"status": "completed"}}),
        )

    monkeypatch.setattr("ai.backtest_executor.run_backtest_session_with_overrides", _fake_session)

    executor = BacktestExecutor()
    out = executor.run(tmp_path / "demo_strategy.py", "20240102", "20240103")

    assert list(out["sum_net_value"]) == [1.0, 1.1]
    assert captured["engine"] == "v2"
    assert captured["overrides"] == {
        "strategy.module": str(tmp_path / "demo_strategy.py"),
        "backtest.start_time": "20240102",
        "backtest.end_time": "20240103",
    }
    assert captured["print_summary"] is False


def test_backtest_executor_v2_runtime_smoke_uses_offline_fixture(monkeypatch, tmp_path: Path) -> None:
    strategy_path = ROOT / "strategies" / "builtin" / "offline_smoke.py"
    with offline_runtime_env(tmp_path, engine="v2"):
        monkeypatch.setattr("ai.backtest_executor.validate_strategy_path_security", lambda path: None)
        monkeypatch.setattr(
            "ai.backtest_executor.get_logger",
            lambda name: SimpleNamespace(info=lambda *args, **kwargs: None, error=lambda *args, **kwargs: None),
        )

        executor = BacktestExecutor()
        merged_df = executor.run(strategy_path, "20250102", "20250331")

    run_result = executor.get_run_result()
    assert run_result is not None
    assert run_result.mode == "curve"
    assert run_result.signal_stock_count == 1
    assert merged_df is not None
    assert "sum_net_value" in merged_df.columns
    assert run_result.final_net_value is not None
    assert run_result.artifacts is not None
    assert run_result.artifacts.stage is not None
    diagnostics = run_result.artifacts.stage.diagnostics
    assert diagnostics["root_v2_runner_mode"] == "interleaved"
    assert diagnostics["production_runner_mode"] == "interleaved"


def test_backtest_executor_v2_interleaved_runtime_smoke_uses_offline_fixture(monkeypatch, tmp_path: Path) -> None:
    strategy_path = ROOT / "strategies" / "builtin" / "offline_smoke.py"
    with offline_runtime_env(tmp_path, engine="v2", v2_runner_mode="interleaved"):
        monkeypatch.setattr("ai.backtest_executor.validate_strategy_path_security", lambda path: None)
        monkeypatch.setattr(
            "ai.backtest_executor.get_logger",
            lambda name: SimpleNamespace(info=lambda *args, **kwargs: None, error=lambda *args, **kwargs: None),
        )

        executor = BacktestExecutor()
        merged_df = executor.run(strategy_path, "20250102", "20250331")

    run_result = executor.get_run_result()
    assert run_result is not None
    assert run_result.mode == "curve"
    assert run_result.signal_stock_count == 1
    assert merged_df is not None
    assert "sum_net_value" in merged_df.columns
    assert run_result.final_net_value is not None
    assert run_result.artifacts is not None
    assert run_result.artifacts.stage is not None
    diagnostics = run_result.artifacts.stage.diagnostics
    assert diagnostics["root_v2_runner_mode"] == "interleaved"
    assert diagnostics["production_runner_mode"] == "interleaved"
