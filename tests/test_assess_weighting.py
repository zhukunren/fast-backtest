from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.portfolio_runner import PortfolioBacktestRunner


def _make_cfg():
    out_dir = ROOT / "output" / "_tmp_assess_weighting"
    return SimpleNamespace(
        run=SimpleNamespace(
            run_mode="assess",
            profile_timing=False,
            fast_pipeline=True,
            build_trade_segments=False,
            clear_outputs=False,
            plot_net_value=False,
            quiet=True,
            compute_metrics=False,
        ),
        backtest=SimpleNamespace(default_stock_code="000001.SZ"),
        portfolio=SimpleNamespace(engine="legacy", initial_capital=1000000.0),
        strategy=SimpleNamespace(module="strategies.builtin.breakout_20"),
        paths=SimpleNamespace(signal_data=str(out_dir / "signal_data")),
    )


def _make_spec():
    return SimpleNamespace(top_n=1, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)


def _make_ctx():
    policy = SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    return SimpleNamespace(execution_policy=policy)


def test_assess_summary_applies_risk_position_weighting():
    cfg = _make_cfg()
    spec = _make_spec()
    ctx = _make_ctx()
    store = SimpleNamespace(signals=SimpleNamespace(backtest_summary_df=None))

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

    patches = [
        patch("backtest.portfolio_runner.get_config", return_value=cfg),
        patch("backtest.portfolio_runner.get_strategy_spec", return_value=spec),
        patch("backtest.portfolio_runner.get_execution_context", return_value=ctx),
        patch("backtest.portfolio_runner.require_store", side_effect=lambda s, name=None: s),
        patch("backtest.portfolio_runner.build_trades_from_signals", return_value=trades_df),
        patch("backtest.portfolio_runner.get_strategy_risk_config", return_value=risk_cfg),
        patch("backtest.portfolio_runner.add_position_and_returns_close_auto", return_value=trading_df),
        patch("backtest.portfolio_runner.apply_risk_control", return_value=risk_weighted_df),
    ]
    for p in patches:
        p.start()
    try:
        runner = PortfolioBacktestRunner(
            start_time="20240101",
            end_time="20240131",
            trade_func=lambda df: df,
            store=store,
        )
        out = runner._build_assess_summary_from_segments(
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
    assert float(out.loc[0, "单笔平均收益率"]) == 0.10
    assert abs(float(out.loc[0, "未加权平均每笔收益率"]) - 0.025) < 1e-12
