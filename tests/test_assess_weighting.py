from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.evaluation.assess import build_assess_summary_from_segments
from backtest.context import create_backtest_context


def _make_cfg():
    out_dir = ROOT / "_pytest_tmp" / "_tmp_assess_weighting"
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
        portfolio=SimpleNamespace(engine="legacy", initial_capital=1000000.0),
        performance=SimpleNamespace(net_value_jit=False),
        strategy=SimpleNamespace(module="strategies.builtin.breakout_20"),
        paths=SimpleNamespace(signal_data=str(out_dir / "signal_data")),
    )


def _make_slot_cfg():
    cfg = _make_cfg()
    cfg.portfolio = SimpleNamespace(
        engine="slot",
        initial_capital=100.0,
        lot_size=1,
        cash_buffer_pct=0.0,
        allow_partial_fill=True,
        max_gross_exposure=1.0,
    )
    cfg.trade_constraints = SimpleNamespace(
        enable_no_trade_day=False,
        enable_limit=False,
        enable_volume_limit=True,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        max_participation_rate=0.5,
    )
    cfg.transaction_cost = SimpleNamespace(
        enable=False,
        commission_rate=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        min_commission=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )
    return cfg


def _make_spec():
    return SimpleNamespace(top_n=1, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def test_assess_summary_applies_risk_position_weighting():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    store = SimpleNamespace(
        signals=SimpleNamespace(backtest_summary_df=None),
        portfolio=SimpleNamespace(portfolio_fills_df=None),
    )
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
        store=store,
    )

    trading_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["000001.SZ", "000001.SZ"],
            "open": [10.0, 10.5],
            "close": [10.2, 10.0],
            "high": [10.3, 10.6],
            "low": [9.9, 9.8],
            "direction": ["buy", "sell"],
            "volume": [1000, 1000],
        }
    )
    trades_df = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "000001.SZ"],
            "买入日": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "盈亏": [0.10, -0.05],
        }
    )
    risk_weighted_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "final_position_ratio": [1.0, 0.0],
        }
    )
    patches = [
        patch("backtest.evaluation.assess.build_assess_trades_from_processed_df", return_value=trades_df),
        patch("backtest.evaluation.assess.add_position_and_returns_close_auto", return_value=trading_df),
        patch("backtest.evaluation.assess.apply_risk_control", return_value=risk_weighted_df),
    ]
    for p in patches:
        p.start()
    try:
        out = build_assess_summary_from_segments(
            ctx,
            {"df_1_1": trading_df},
            assess_stock_count=1,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "交易笔数"]) == 1
    assert int(out.loc[0, "收益率为正的交易笔数"]) == 1
    assert int(out.loc[0, "收益率为负的交易笔数"]) == 0
    assert int(out.loc[0, "收益率为0的交易笔数"]) == 0
    assert float(out.loc[0, "胜率"]) == 1.0
    assert float(out.loc[0, "单笔平均收益率"]) == 0.10
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.025) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.025) < 1e-12


def test_assess_summary_handles_duplicate_trade_dates_from_segments():
    cfg = _make_cfg()
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = SimpleNamespace(
        enabled=False,
        enable_nv=False,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    store = SimpleNamespace(
        signals=SimpleNamespace(backtest_summary_df=None),
        portfolio=SimpleNamespace(portfolio_fills_df=None),
    )
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
        store=store,
    )

    trading_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-04", "2024-01-05", "2024-01-06"]
            ),
            "stock_code": ["AAA", "AAA", "AAA", "BBB", "BBB", "BBB"],
            "open": [9.0, 10.0, 11.0, 19.0, 20.0, 21.0],
            "close": [9.5, 11.0, 12.0, 19.5, 21.0, 22.0],
            "high": [9.5, 11.0, 12.0, 19.5, 21.0, 22.0],
            "low": [9.0, 10.0, 11.0, 19.0, 20.0, 21.0],
            "direction": ["buy", "", "sell", "buy", "", "sell"],
            "volume": [1000, 1000, 1000, 1000, 1000, 1000],
        }
    )

    out = build_assess_summary_from_segments(
        ctx,
        {"df_1_1": trading_df},
        assess_stock_count=2,
    )

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "交易笔数"]) == 2
    assert int(out.loc[0, "未加权交易笔数"]) == 2
    assert int(out.loc[0, "收益率为正的交易笔数"]) == 2
    assert int(out.loc[0, "收益率为负的交易笔数"]) == 0
    assert int(out.loc[0, "收益率为0的交易笔数"]) == 0
    assert float(out.loc[0, "胜率"]) == 1.0
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.15) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.15) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率"]) - 0.15) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率*交易笔数"]) - 0.30) < 1e-12
    assert abs(float(out.loc[0, "控仓加权交易权重"]) - 2.0) < 1e-12


def test_assess_summary_uses_processed_slot_trades_for_partial_sell_roundtrip():
    cfg = _make_slot_cfg()
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = SimpleNamespace(
        enabled=False,
        enable_nv=False,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    store = SimpleNamespace(
        signals=SimpleNamespace(backtest_summary_df=None),
        portfolio=SimpleNamespace(portfolio_fills_df=None),
    )
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
        store=store,
    )

    trading_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.0, 10.0, 20.0],
            "close": [10.0, 10.0, 10.0, 20.0],
            "high": [10.0, 10.0, 10.0, 20.0],
            "low": [10.0, 10.0, 10.0, 20.0],
            "volume": [1000.0, 20.0, 10.0, 10.0],
            "direction": ["buy", "", "sell", ""],
        }
    )

    out = build_assess_summary_from_segments(
        ctx,
        {"df_1_1": trading_df},
        assess_stock_count=1,
    )

    assert isinstance(out, pd.DataFrame)
    assert int(out.loc[0, "交易笔数"]) == 1
    assert int(out.loc[0, "未加权交易笔数"]) == 1
    assert int(out.loc[0, "收益率为正的交易笔数"]) == 1
    assert int(out.loc[0, "收益率为负的交易笔数"]) == 0
    assert int(out.loc[0, "收益率为0的交易笔数"]) == 0
    assert abs(float(out.loc[0, "胜率"]) - 1.0) < 1e-12
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.5) < 1e-12
    assert abs(float(out.loc[0, "按股票等权平均单笔收益率"]) - 0.5) < 1e-12
    assert abs(float(out.loc[0, "单笔平均收益率"]) - 0.5) < 1e-12
