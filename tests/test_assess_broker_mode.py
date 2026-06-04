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

from backtest.evaluation.assess import (
    build_assess_summary,
    build_assess_summary_from_broker,
    build_assess_trades_from_broker_fills,
    load_assess_broker_fills,
)
from backtest.context import create_backtest_context
from core.exceptions import DataValidationError
from backtest.portfolio_runner import (
    PortfolioBacktestRunner,
    PortfolioStageRunner,
    SignalPipelineRunner,
    _build_assess_stock_scope,
)
from backtest.results import PortfolioStageResult, SignalPipelineResult


pytestmark = pytest.mark.integration


def _make_cfg():
    out_dir = ROOT / "_pytest_tmp" / "_tmp_assess_broker"
    return SimpleNamespace(
        run=SimpleNamespace(
            run_mode="assess",
            profile_timing=False,
            fast_pipeline=True,
            build_topn_trade_segments_report=False,
            clear_outputs=False,
            plot_net_value=False,
            quiet=True,
            compute_metrics=False,
        ),
        backtest=SimpleNamespace(default_stock_code="000001.SZ"),
        portfolio=SimpleNamespace(engine="broker", initial_capital=1000000.0),
        strategy=SimpleNamespace(module="strategy_library.builtin.breakout_20"),
        paths=SimpleNamespace(
            signal_data=str(out_dir / "signal_data"),
            net_value_unique_date=out_dir / "net_value_unique_date",
        ),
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


def _make_ctx(cfg, spec, policy, risk_cfg):
    return create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )


def test_assess_mode_supports_broker_and_outputs_weighted_unweighted_metrics():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()

    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100],
            "price": [10.0, 11.0, 20.0, 18.0],
        }
    )
    risk_cfg = SimpleNamespace(enabled=False)
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    top10_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04"]),
            "stock_code": ["000001.SZ", "000002.SZ"],
            "direction": ["buy", "buy"],
        }
    )
    trade_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]).tolist()
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-04"]),
            "utilization_rate": [1.0, 0.0],
        }
    )
    pipeline_result = SignalPipelineResult.with_topn(
        stock_results=[{"stock_code": "000001.SZ"}, {"stock_code": "000002.SZ"}],
        topn_df=top10_df,
        trade_days=pd.DatetimeIndex(trade_days),
    )
    patches = [
        patch.object(SignalPipelineRunner, "run", return_value=pipeline_result),
        patch(
            "backtest.portfolio_runner._load_assess_mode_deps",
            return_value=SimpleNamespace(
                evaluate_topn_signal_trade_segments=lambda *args, **kwargs: (pd.DataFrame(), pd.DataFrame()),
                build_assess_summary=build_assess_summary,
                attach_topn_trade_segments_summary=lambda summary_df, topn_summary_df: summary_df,
            ),
        ),
        patch.object(
            PortfolioStageRunner,
            "run",
            return_value=PortfolioStageResult(merged_df=merged_df, portfolio_fills_df=fills_df),
        ),
    ]
    for p in patches:
        p.start()
    try:
        runner = PortfolioBacktestRunner(
            ctx=ctx,
            start_time="20240101",
            end_time="20240131",
            trade_func=lambda df: df,
        )
        out = runner._run_assess_mode_result().summary_df_or_none()
    finally:
        for p in reversed(patches):
            p.stop()

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "评估股票数"]) == 2
    assert int(out.loc[0, "交易笔数"]) == 1
    assert int(out.loc[0, "未加权交易笔数"]) == 2
    assert int(out.loc[0, "收益率为正的交易笔数"]) == 1
    assert int(out.loc[0, "收益率为负的交易笔数"]) == 0
    assert int(out.loc[0, "收益率为0的交易笔数"]) == 0
    assert float(out.loc[0, "胜率"]) == 1.0
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.0) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.0) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率"]) - 0.1) < 1e-12
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 1.0) < 1e-12


def test_build_assess_stock_scope_normalizes_unique_codes():
    top10_df = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", " 000002.SZ ", "000001.SZ", "", None],
        }
    )

    codes, count = _build_assess_stock_scope(top10_df)

    assert codes == {"000001.SZ", "000002.SZ", "None"}
    assert count == 3


def test_assess_broker_requires_explicit_fills_df():
    with pytest.raises(DataValidationError):
        load_assess_broker_fills(fills_df=None)


def test_assess_broker_applies_risk_cfg_weighting_to_trade_weights():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-03", "2024-01-04"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100],
            "price": [10.0, 11.0, 20.0, 18.0],
        }
    )
    risk_cfg = SimpleNamespace(
        enabled=True,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        warn_dd=-1.0,
        danger_dd=-2.0,
        lock_dd=-3.0,
        nv_ratios=(1.0, 0.8, 0.5, 0.0),
        dd_ratios=(1.0, 1.0, 1.0, 1.0),
    )
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "net_value": [1.0, 0.79, 0.79],
            "utilization_rate": [1.0, 1.0, 1.0],
        }
    )
    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=2,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "交易笔数"]) == 2
    assert int(out.loc[0, "未加权交易笔数"]) == 2
    assert float(out.loc[0, "胜率"]) == 0.5
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.0) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.0) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率"]) - (0.05 / 1.5)) < 1e-12
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 1.5) < 1e-12


def test_assess_broker_keeps_unclosed_trade_as_neutral_return():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1"],
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["000001.SZ"],
            "side": ["buy"],
            "qty": [100],
            "price": [10.0],
        }
    )
    risk_cfg = SimpleNamespace(enabled=False)
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "utilization_rate": [1.0],
        }
    )
    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=1,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "交易笔数"]) == 1
    assert int(out.loc[0, "未加权交易笔数"]) == 1
    assert int(out.loc[0, "收益率为0的交易笔数"]) == 1
    assert float(out.loc[0, "胜率"]) == 0.0
    assert abs(float(out.loc[0, "单笔平均收益率"])) < 1e-12
    assert abs(float(out.loc[0, "未加权平均每笔收益率"])) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"])) < 1e-12


def test_assess_broker_prefers_existing_final_position_ratio():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-03", "2024-01-04"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100],
            "price": [10.0, 11.0, 20.0, 18.0],
        }
    )
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=True,
        nv_warn=0.95,
        nv_danger=0.9,
        nv_clear=0.8,
        warn_dd=-0.05,
        danger_dd=-0.1,
        lock_dd=-0.2,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "net_value": [1.0, 0.79, 0.79],
            "final_position_ratio": [1.0, 1.0, 1.0],
        }
    )
    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=2,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 2.0) < 1e-12


def test_assess_broker_prefers_effective_position_ratio_over_final_position_ratio():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["000001.SZ", "000001.SZ"],
            "side": ["buy", "sell"],
            "qty": [100, 100],
            "price": [10.0, 11.0],
        }
    )
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=True,
        nv_warn=0.95,
        nv_danger=0.9,
        nv_clear=0.8,
        warn_dd=-0.05,
        danger_dd=-0.1,
        lock_dd=-0.2,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "final_position_ratio": [1.0, 1.0],
            "effective_position_ratio": [0.6, 0.0],
        }
    )

    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=1,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 0.6) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率"]) - 0.1) < 1e-12


def test_assess_broker_rebuild_respects_enable_flags():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-03", "2024-01-04"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100],
            "price": [10.0, 11.0, 20.0, 18.0],
        }
    )
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=False,
        nv_warn=0.95,
        nv_danger=0.9,
        nv_clear=0.8,
        warn_dd=-0.05,
        danger_dd=-0.1,
        lock_dd=-0.2,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "net_value": [1.0, 0.79, 0.79],
        }
    )
    out = build_assess_summary_from_broker(
        ctx,
        merged_df=merged_df,
        assess_stock_count=2,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 2.0) < 1e-12


def test_assess_broker_outputs_stock_equal_average_trade_return():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3", "order_4", "order_5", "order_6"],
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06", "2024-01-07"]
            ),
            "stock_code": ["000001.SZ", "000001.SZ", "000001.SZ", "000001.SZ", "000002.SZ", "000002.SZ"],
            "side": ["buy", "sell", "buy", "sell", "buy", "sell"],
            "qty": [100, 100, 100, 100, 100, 100],
            "price": [10.0, 11.0, 10.0, 12.0, 20.0, 20.0],
        }
    )
    risk_cfg = SimpleNamespace(enabled=False)
    ctx = _make_ctx(cfg, spec, policy, risk_cfg)

    out = build_assess_summary_from_broker(
        ctx,
        merged_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "utilization_rate": [1.0]}),
        assess_stock_count=2,
        fills_df=fills_df,
    )

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "未加权交易笔数"]) == 3
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.10) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.075) < 1e-12


def test_assess_broker_trade_returns_include_fill_costs():
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["000001.SZ", "000001.SZ"],
            "side": ["buy", "sell"],
            "qty": [100, 100],
            "price": [10.0, 11.0],
            "commission": [10.0, 11.0],
            "stamp_tax": [0.0, 0.0],
            "total_cost": [10.0, 11.0],
            "cash_delta": [-1010.0, 1089.0],
        }
    )

    out = build_assess_trades_from_broker_fills(fills_df)

    assert isinstance(out, pd.DataFrame)
    assert len(out) == 1
    assert abs(float(out.loc[0, "盈亏"]) - ((1089.0 / 1010.0) - 1.0)) < 1e-12


def test_assess_broker_trade_reconstruction_merges_risk_fill_attrs():
    fills_df = pd.DataFrame(
        {
            "order_id": ["order_1", "order_2", "order_3"],
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-05", "2024-01-06"]),
            "stock_code": ["000001.SZ", "000001.SZ", "000001.SZ"],
            "side": ["buy", "buy", "sell"],
            "qty": [100, 100, 100],
            "price": [10.0, 8.0, 9.0],
            "cash_delta": [-1000.0, -800.0, 900.0],
        }
    )
    fills_df.attrs["risk_fills_df"] = pd.DataFrame(
        {
            "order_id": ["risk_1"],
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["000001.SZ"],
            "side": ["sell"],
            "qty": [100],
            "price": [7.0],
            "cash_delta": [700.0],
            "source": ["risk"],
        }
    )

    out = build_assess_trades_from_broker_fills(fills_df)

    assert isinstance(out, pd.DataFrame)
    assert len(out) == 2
    assert out["买入日"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-02", "2024-01-05"]
    assert out["卖出日"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-03", "2024-01-06"]
    assert abs(float(out.loc[0, "盈亏"]) + 0.3) < 1e-12
    assert abs(float(out.loc[1, "盈亏"]) - 0.125) < 1e-12
