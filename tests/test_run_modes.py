from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.context import create_backtest_context
from backtest.portfolio_runner import (
    PortfolioBacktestRunner,
    PortfolioStageRunner,
    SignalPipelineRunner,
    run_portfolio_backtest_result,
)
from backtest.results import (
    AllocationBuildResult,
    PortfolioStageResult,
    SignalPipelineResult,
    TradeSegmentsBuildResult,
)

pytestmark = pytest.mark.integration


def _make_cfg(mode: str):
    out_dir = ROOT / "_pytest_tmp" / "_tmp_run_modes"
    return SimpleNamespace(
        run=SimpleNamespace(
            run_mode=mode,
            profile_timing=False,
            fast_pipeline=True,
            build_topn_trade_segments_report=False,
            clear_outputs=False,
            plot_net_value=False,
            quiet=True,
            compute_metrics=False,
        ),
        backtest=SimpleNamespace(default_stock_code="000001.SZ"),
        portfolio=SimpleNamespace(engine="legacy"),
        performance=SimpleNamespace(net_value_jit=False),
        strategy=SimpleNamespace(module="strategy_library.builtin.breakout_20"),
        paths=SimpleNamespace(signal_data=str(out_dir / "signal_data")),
    )


def _make_spec():
    return SimpleNamespace(top_n=1, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _make_risk_cfg():
    return SimpleNamespace(enabled=False)


def _make_pipeline_result(
    *,
    stock_results,
    top10_df,
    trade_days,
    backtest_summary_df=None,
    daily_summary_df=None,
    trade_segments_result=None,
):
    return SignalPipelineResult.with_topn(
        stock_results=stock_results,
        topn_df=top10_df,
        trade_days=pd.DatetimeIndex(trade_days),
        backtest_summary_df=backtest_summary_df,
        daily_summary_df=daily_summary_df,
        trade_segments_result=trade_segments_result,
    )


def _common_patches():
    return [
        patch(
            "backtest.portfolio_runner._load_output_deps",
            return_value=SimpleNamespace(
                write_strategy_spec=lambda *args, **kwargs: None,
                write_portfolio_artifact_outputs=lambda *args, **kwargs: None,
                plot_net_value=lambda df: None,
            ),
        ),
    ]


def test_plain_callable_does_not_force_load_cfg_strategy():
    cfg = _make_cfg(mode="curve")
    cfg.strategy.module = "strategy_library.builtin.__missing_for_callable_test__"
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    top10_df = pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["000001.SZ"], "direction": ["buy"]})
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    merged_df = pd.DataFrame({"trade_date": trade_days, "sum_net_value": [1.0, 1.1]})

    patches = _common_patches() + [
        patch.object(
            SignalPipelineRunner,
            "run",
            return_value=_make_pipeline_result(
                stock_results=[{"stock_code": "000001.SZ"}],
                top10_df=top10_df,
                trade_days=trade_days,
            ),
        ),
        patch.object(PortfolioStageRunner, "run", return_value=PortfolioStageResult(merged_df=merged_df)),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert result.final_net_value == 1.1


def test_curve_mode_runs_portfolio_net_value_pipeline():
    cfg = _make_cfg(mode="curve")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    seen = {"compute_override": None}

    def _fake_signal_pipeline_run(*args, **kwargs):
        seen["compute_override"] = kwargs.get("compute_metrics_override")
        return _make_pipeline_result(
            stock_results=[{"stock_code": "000001.SZ"}],
            top10_df=top10_df,
            trade_days=trade_days,
        )

    top10_df = pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["000001.SZ"], "direction": ["buy"]})
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    merged_df = pd.DataFrame({"trade_date": trade_days, "sum_net_value": [1.0, 1.1]})

    patches = _common_patches() + [
        patch.object(SignalPipelineRunner, "run", side_effect=_fake_signal_pipeline_run),
        patch.object(PortfolioStageRunner, "run", return_value=PortfolioStageResult(merged_df=merged_df)),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert seen["compute_override"] is False
    out = result.merged_df_or_none()
    assert isinstance(out, pd.DataFrame)
    assert "sum_net_value" in out.columns


def test_fixed_rebalance_engine_bypasses_signal_pipeline():
    cfg = _make_cfg(mode="curve")
    cfg.portfolio.engine = "fixed_rebalance"
    cfg.fixed_rebalance = SimpleNamespace(symbol_type="etf", rebalance_frequency="month_start")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 1.05],
        }
    )
    stage_result = PortfolioStageResult(
        merged_df=merged_df,
        portfolio_orders_df=pd.DataFrame([{"order_id": "order_1"}]),
        portfolio_fills_df=pd.DataFrame([{"order_id": "order_1"}]),
        diagnostics={"target_count": 2},
    )

    with (
        patch(
            "backtest.fixed_rebalance_runner.build_fixed_rebalance_stage_result",
            return_value=stage_result,
        ) as fixed_run,
        patch.object(
            SignalPipelineRunner,
            "run",
            side_effect=AssertionError("fixed_rebalance should not call SignalPipelineRunner.run"),
        ),
        patch.object(
            PortfolioStageRunner,
            "run",
            side_effect=AssertionError("fixed_rebalance should not call PortfolioStageRunner.run"),
        ),
    ):
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )

    fixed_run.assert_called_once()
    assert result.mode == "fixed_rebalance"
    assert result.signal_stock_count == 2
    assert result.final_net_value == 1.05
    assert result.portfolio_orders_df_or_none() is not None
    assert result.portfolio_fills_df_or_none() is not None


def test_curve_mode_preserves_full_trade_days_into_portfolio_stage():
    cfg = _make_cfg(mode="curve")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    seen = {"trade_days_stage": None}

    top10_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-05")],
            "stock_code": ["000001.SZ", "000001.SZ"],
            "direction": ["buy", "buy"],
        }
    )
    trade_days = pd.to_datetime(
        ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
    ).tolist()
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-04", "2024-01-05"]),
            "sum_net_value": [1.0, 1.05, 1.1],
        }
    )

    def _fake_portfolio_stage_run(*args, **kwargs):
        trade_days_val = kwargs.get("trade_days")
        seen["trade_days_stage"] = list(trade_days_val) if trade_days_val is not None else []
        return PortfolioStageResult(merged_df=merged_df)

    patches = _common_patches() + [
        patch.object(
            SignalPipelineRunner,
            "run",
            return_value=_make_pipeline_result(
                stock_results=[{"stock_code": "000001.SZ"}],
                top10_df=top10_df,
                trade_days=trade_days,
            ),
        ),
        patch.object(PortfolioStageRunner, "run", side_effect=_fake_portfolio_stage_run),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    expected_trade_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]).tolist()
    assert seen["trade_days_stage"] == expected_trade_days
    out = result.merged_df_or_none()
    assert isinstance(out, pd.DataFrame)


def test_curve_mode_surfaces_explicit_signal_artifacts_without_store():
    cfg = _make_cfg(mode="curve")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    top10_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02")],
            "stock_code": ["000001.SZ"],
            "direction": ["buy"],
        }
    )
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    merged_df = pd.DataFrame({"trade_date": trade_days, "sum_net_value": [1.0, 1.1]})
    backtest_summary_df = pd.DataFrame([{"stock_code": "000001.SZ", "交易笔数": 1}])
    daily_summary_df = pd.DataFrame(
        [{"trade_date": pd.Timestamp("2024-01-02"), "signal_cnt": 1, "candidate_cnt": 1, "top_cnt": 1}]
    )
    all_trade_dates_df = pd.DataFrame(
        [
            {
                "trade_date": pd.Timestamp("2024-01-02"),
                "stock_code": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "direction": "buy",
                "buy_price": 10.0,
                "sell_price": None,
                "trade_return": None,
            }
        ]
    )
    all_trade_dates_report_df = pd.DataFrame(
        [{"trade_date": pd.Timestamp("2024-01-02"), "stock_code": "000001.SZ", "status": "ok", "reason": ""}]
    )
    topn_trade_segments_df = pd.DataFrame(
        [
            {
                "trade_date": pd.Timestamp("2024-01-02"),
                "stock_code": "000001.SZ",
                "buy_date": pd.Timestamp("2024-01-02"),
                "sell_date": pd.Timestamp("2024-01-03"),
                "trade_return": 0.1,
                "segment_rows": 2,
            }
        ]
    )
    topn_trade_segments_summary_df = pd.DataFrame([{"TopN后交易段交易笔数": 1}])
    trade_segments_result = TradeSegmentsBuildResult(
        all_trade_dates_df=all_trade_dates_df,
        report_df=all_trade_dates_report_df,
        topn_trade_segments_df=topn_trade_segments_df,
        topn_trade_segments_summary_df=topn_trade_segments_summary_df,
    )

    patches = [
        patch(
            "backtest.portfolio_runner._load_output_deps",
            return_value=SimpleNamespace(
                write_strategy_spec=lambda *args, **kwargs: None,
                write_portfolio_artifact_outputs=lambda *args, **kwargs: None,
                plot_net_value=lambda df: None,
            ),
        ),
        patch.object(
            SignalPipelineRunner,
            "run",
            return_value=_make_pipeline_result(
                stock_results=[{"stock_code": "000001.SZ"}],
                top10_df=top10_df,
                trade_days=trade_days,
                backtest_summary_df=backtest_summary_df,
                daily_summary_df=daily_summary_df,
                trade_segments_result=trade_segments_result,
            ),
        ),
        patch.object(PortfolioStageRunner, "run", return_value=PortfolioStageResult(merged_df=merged_df)),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
            strategy=SimpleNamespace(),
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert result.artifacts_or_none() is not None
    assert result.backtest_summary_df_or_none() is not None
    assert result.backtest_summary_df_or_none().equals(backtest_summary_df)
    assert result.signal_daily_summary_df_or_none() is not None
    assert result.signal_daily_summary_df_or_none().equals(daily_summary_df)
    assert result.topn_trade_segments_summary_df_or_none() is not None
    assert result.topn_trade_segments_summary_df_or_none().equals(topn_trade_segments_summary_df)
    assert result.topn_trade_segments_df_or_none() is not None
    assert result.topn_trade_segments_df_or_none().equals(topn_trade_segments_df)
    assert result.require_artifacts().topn_segments_or_empty().all_trade_dates_df.equals(all_trade_dates_df)


def test_fast_pipeline_skips_strategy_spec_and_artifact_writes():
    cfg = _make_cfg(mode="curve")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    top10_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02")],
            "stock_code": ["000001.SZ"],
            "direction": ["buy"],
        }
    )
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    merged_df = pd.DataFrame({"trade_date": trade_days, "sum_net_value": [1.0, 1.1]})

    with (
        patch("backtest.portfolio_runner._load_output_deps") as output_deps_loader,
        patch.object(
            SignalPipelineRunner,
            "run",
            return_value=_make_pipeline_result(
                stock_results=[{"stock_code": "000001.SZ"}],
                top10_df=top10_df,
                trade_days=trade_days,
            ),
        ),
        patch.object(PortfolioStageRunner, "run", return_value=PortfolioStageResult(merged_df=merged_df)),
    ):
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )

    assert isinstance(result.merged_df_or_none(), pd.DataFrame)
    output_deps_loader.assert_not_called()


def test_curve_mode_returns_artifacts_only_when_signal_pipeline_has_no_topn():
    cfg = _make_cfg(mode="curve")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    pipeline_result = SignalPipelineResult.without_topn(
        stock_results=[{"stock_code": "000001.SZ"}, {"stock_code": "000002.SZ"}],
        backtest_summary_df=pd.DataFrame([{"stock_code": "000001.SZ", "交易笔数": 1}]),
        daily_summary_df=pd.DataFrame(
            [{"trade_date": pd.Timestamp("2024-01-02"), "signal_cnt": 2, "candidate_cnt": 2, "top_cnt": 0}]
        ),
    )

    with (
        patch(
            "backtest.portfolio_runner._load_output_deps",
            return_value=SimpleNamespace(
                write_strategy_spec=lambda *args, **kwargs: None,
                write_portfolio_artifact_outputs=lambda *args, **kwargs: None,
                plot_net_value=lambda df: None,
            ),
        ),
        patch.object(SignalPipelineRunner, "run", return_value=pipeline_result),
        patch.object(
            PortfolioStageRunner,
            "run",
            side_effect=AssertionError("curve mode should not call PortfolioStageRunner.run without topn"),
        ),
    ):
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )

    assert result.merged_df_or_none() is None
    assert result.signal_stock_count == 2
    assert result.artifacts_or_none() is not None
    assert result.backtest_summary_df_or_none() is not None
    assert result.signal_daily_summary_df_or_none() is not None


def test_assess_mode_summarizes_trading_segments_instead_of_full_stock_results():
    cfg = _make_cfg(mode="assess")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    seen = {
        "compute_override": None,
        "run_signal_pipeline_called": False,
        "build_topn_trade_segments_called": False,
        "build_trade_segments_called": False,
        "topn_eval_called": False,
        "topn_eval_trade_days": None,
        "stock_results_passed": "unset",
        "trading_dfs_passed": None,
    }

    def _fake_signal_pipeline_run(*args, **kwargs):
        seen["compute_override"] = kwargs.get("compute_metrics_override")
        seen["run_signal_pipeline_called"] = True
        seen["build_topn_trade_segments_called"] = kwargs.get("build_topn_trade_segments")
        return _make_pipeline_result(
            stock_results=[{"stock_code": "000001.SZ", "交易笔数": 2, "单笔平均收益率": 0.15}],
            top10_df=top10_df,
            trade_days=trade_days,
        )

    top10_df = pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["000001.SZ"], "direction": ["buy"]})
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]

    def _fake_build_trade_segments(*args, **kwargs):
        seen["build_trade_segments_called"] = True
        return AllocationBuildResult(
            trading_dfs={
                "df_1_1": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                        "stock_code": ["000001.SZ", "000001.SZ"],
                        "open": [10.0, 10.0],
                        "close": [10.0, 11.0],
                        "high": [10.0, 11.0],
                        "low": [10.0, 10.0],
                        "direction": ["buy", "sell"],
                        "volume": [1000.0, 1000.0],
                    }
                )
            }
        )

    def _capture_build_assess_summary(*args, **kwargs):
        seen["stock_results_passed"] = kwargs.get("stock_results")
        seen["trading_dfs_passed"] = kwargs.get("trading_dfs")
        from backtest.evaluation.assess import build_assess_summary as _build_assess_summary

        return _build_assess_summary(*args, **kwargs)

    patches = _common_patches() + [
        patch.object(SignalPipelineRunner, "run", side_effect=_fake_signal_pipeline_run),
        patch(
            "backtest.portfolio_runner._load_vectorized_stage_deps",
            return_value=SimpleNamespace(
                build_trade_segments=_fake_build_trade_segments,
                merge_net_value_result_from_trading_dfs=lambda *args, **kwargs: None,
            ),
        ),
        patch(
            "backtest.portfolio_runner._load_assess_mode_deps",
            return_value=SimpleNamespace(
                evaluate_topn_signal_trade_segments=lambda *args, **kwargs: (
                    seen.__setitem__("topn_eval_called", True),
                    seen.__setitem__("topn_eval_trade_days", kwargs.get("trade_days")),
                    (pd.DataFrame(), pd.DataFrame()),
                )[-1],
                build_assess_summary=_capture_build_assess_summary,
                attach_topn_trade_segments_summary=lambda summary_df, topn_summary_df: summary_df,
            ),
        ),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert seen["compute_override"] is False
    assert seen["run_signal_pipeline_called"] is True
    assert seen["build_topn_trade_segments_called"] is False
    assert seen["topn_eval_called"] is True
    assert list(seen["topn_eval_trade_days"]) == trade_days
    assert seen["build_trade_segments_called"] is True
    assert seen["stock_results_passed"] is None
    assert isinstance(seen["trading_dfs_passed"], dict)
    out = result.summary_df_or_none()
    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "交易笔数"]) == 1
    assert abs(float(out.loc[0, "单笔平均收益率"]) - 0.1) < 1e-12


def test_assess_mode_returns_artifacts_only_when_signal_pipeline_has_no_topn():
    cfg = _make_cfg(mode="assess")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    pipeline_result = SignalPipelineResult.without_topn(
        stock_results=[{"stock_code": "000001.SZ"}],
        daily_summary_df=pd.DataFrame(
            [{"trade_date": pd.Timestamp("2024-01-02"), "signal_cnt": 1, "candidate_cnt": 1, "top_cnt": 0}]
        ),
    )

    with (
        patch(
            "backtest.portfolio_runner._load_output_deps",
            return_value=SimpleNamespace(
                write_strategy_spec=lambda *args, **kwargs: None,
                write_portfolio_artifact_outputs=lambda *args, **kwargs: None,
                plot_net_value=lambda df: None,
            ),
        ),
        patch.object(SignalPipelineRunner, "run", return_value=pipeline_result),
        patch.object(
            PortfolioStageRunner,
            "run",
            side_effect=AssertionError("assess mode should not call PortfolioStageRunner.run without topn"),
        ),
    ):
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )

    assert result.summary_df_or_none() is None
    assert result.mode == "assess"
    assert result.artifacts_or_none() is not None
    assert result.signal_daily_summary_df_or_none() is not None


def test_assess_mode_ignores_topn_trade_segment_failures():
    cfg = _make_cfg(mode="assess")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    top10_df = pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["000001.SZ"], "direction": ["buy"]})
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]

    patches = [
        patch(
            "backtest.portfolio_runner._load_output_deps",
            return_value=SimpleNamespace(
                write_strategy_spec=lambda *args, **kwargs: None,
                write_portfolio_artifact_outputs=lambda *args, **kwargs: None,
                plot_net_value=lambda df: seen.__setitem__("plot_called", True),
            ),
        ),
        patch.object(
            SignalPipelineRunner,
            "run",
            return_value=_make_pipeline_result(
                stock_results=[{"stock_code": "000001.SZ", "交易笔数": 1, "单笔平均收益率": 0.1}],
                top10_df=top10_df,
                trade_days=trade_days,
            ),
        ),
        patch(
            "backtest.portfolio_runner._load_vectorized_stage_deps",
            return_value=SimpleNamespace(
                build_trade_segments=lambda *args, **kwargs: AllocationBuildResult(
                    trading_dfs={"df_1_1": pd.DataFrame()}
                ),
                merge_net_value_result_from_trading_dfs=lambda *args, **kwargs: None,
            ),
        ),
        patch(
            "backtest.portfolio_runner._load_assess_mode_deps",
            return_value=SimpleNamespace(
                evaluate_topn_signal_trade_segments=lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
                build_assess_summary=(
                    lambda *args, **kwargs: __import__(
                        "backtest.evaluation.assess",
                        fromlist=["build_assess_summary"],
                    ).build_assess_summary(*args, **kwargs)
                ),
                attach_topn_trade_segments_summary=(
                    lambda summary_df, topn_summary_df: __import__(
                        "backtest.evaluation.assess",
                        fromlist=["attach_topn_trade_segments_summary"],
                    ).attach_topn_trade_segments_summary(summary_df, topn_summary_df)
                ),
            ),
        ),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    out = result.summary_df_or_none()
    assert isinstance(out, pd.DataFrame)
    assert "交易笔数" in out.columns
    assert "TopN后交易段交易笔数" not in out.columns
    assert result.artifacts_or_none() is not None
    summary_df = result.topn_trade_segments_summary_df_or_none()
    assert isinstance(summary_df, pd.DataFrame)
    assert summary_df.empty


def test_backtest_summary_stats_does_not_log_stale_actual_segment_metrics():
    cfg = _make_cfg(mode="curve")
    cfg.run.compute_metrics = True
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )
    runner = PortfolioBacktestRunner(
        ctx=ctx,
        start_time="20240101",
        end_time="20240131",
        trade_func=lambda df: df,
    )
    metrics: list[str] = []
    items = [
        {
            "stock_code": "000001.SZ",
            "交易笔数": 2,
            "收益率为正的交易笔数": 1,
            "收益率为负的交易笔数": 1,
            "收益率为0的交易笔数": 0,
            "单笔平均收益率*交易笔数": 0.05,
        }
    ]

    with patch("backtest.portfolio_runner.log_metric", side_effect=lambda name, logger=None, **kwargs: metrics.append(name)):
        runner._print_backtest_summary_stats(items)

    assert "actual_segment_trade_count" not in metrics
    assert "actual_segment_avg_trade_return" not in metrics
    assert "actual_segment_win_rate" not in metrics


def test_single_mode_runs_backtest_one_stock_only():
    cfg = _make_cfg(mode="single")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    seen = {"return_payload": None}

    equity_curve = pd.DataFrame(
        {
            "equity": [1.0, 1.2],
            "position": [0, 1],
            "daily_return": [0.0, 0.2],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )
    single_payload = {
        "summary": {"stock_code": "000001.SZ", "交易笔数": 1, "胜率": 1.0},
        "trades_df": pd.DataFrame(),
        "equity_curve": equity_curve,
    }

    def _fake_backtest_one_stock(*args, **kwargs):
        seen["return_payload"] = kwargs.get("return_payload")
        return single_payload

    patches = _common_patches() + [
        patch("backtest.single_runner.backtest_one_stock", side_effect=_fake_backtest_one_stock),
        patch.object(SignalPipelineRunner, "run", side_effect=AssertionError("single mode should not call SignalPipelineRunner.run")),
        patch.object(PortfolioStageRunner, "run", side_effect=AssertionError("single mode should not call PortfolioStageRunner.run")),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
        out = result.merged_df_or_none()
    finally:
        for p in reversed(patches):
            p.stop()

    assert isinstance(out, pd.DataFrame)
    assert "sum_net_value" in out.columns
    assert len(out) == 2
    assert seen["return_payload"] is True


def test_curve_mode_plots_net_value_when_enabled():
    cfg = _make_cfg(mode="curve")
    cfg.run.plot_net_value = True
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    seen = {"plot_called": False}

    top10_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02")],
            "stock_code": ["000001.SZ"],
            "direction": ["buy"],
        }
    )
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    merged_df = pd.DataFrame({"trade_date": trade_days, "sum_net_value": [1.0, 1.1]})

    patches = [
        patch(
            "backtest.portfolio_runner._load_output_deps",
            return_value=SimpleNamespace(
                write_strategy_spec=lambda *args, **kwargs: None,
                write_portfolio_artifact_outputs=lambda *args, **kwargs: None,
                plot_net_value=lambda df: seen.__setitem__("plot_called", True),
            ),
        ),
        patch.object(
            SignalPipelineRunner,
            "run",
            return_value=_make_pipeline_result(
                stock_results=[{"stock_code": "000001.SZ"}],
                top10_df=top10_df,
                trade_days=trade_days,
            ),
        ),
        patch.object(PortfolioStageRunner, "run", return_value=PortfolioStageResult(merged_df=merged_df)),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    out = result.merged_df_or_none()
    assert isinstance(out, pd.DataFrame)
    assert seen["plot_called"] is True


def test_single_mode_plots_single_stock_outputs_when_enabled():
    cfg = _make_cfg(mode="single")
    cfg.run.plot_net_value = True
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    seen = {"plot_called": False}

    equity_curve = pd.DataFrame(
        {
            "equity": [1.0, 1.1],
            "position": [0, 1],
            "daily_return": [0.0, 0.1],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )
    price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "close": [10.0, 10.5],
            "direction": ["buy", "sell"],
        }
    )
    single_payload = {
        "summary": {"stock_code": "000001.SZ", "交易笔数": 1, "胜率": 1.0},
        "trades_df": pd.DataFrame(),
        "equity_curve": equity_curve,
        "price_df": price_df,
    }

    def _fake_plot(*args, **kwargs):
        seen["plot_called"] = True

    patches = _common_patches() + [
        patch("backtest.single_runner.backtest_one_stock", return_value=single_payload),
        patch("backtest.single_runner._plot_single_stock_outputs", side_effect=_fake_plot),
    ]
    for p in patches:
        p.start()
    try:
        result = run_portfolio_backtest_result(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
        out = result.merged_df_or_none()
    finally:
        for p in reversed(patches):
            p.stop()

    assert isinstance(out, pd.DataFrame)
    assert seen["plot_called"] is True
