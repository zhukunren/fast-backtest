from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.portfolio_runner import run_portfolio_backtest


def _make_cfg(mode: str):
    out_dir = ROOT / "output" / "_tmp_run_modes"
    return SimpleNamespace(
        run=SimpleNamespace(
            run_mode=mode,
            profile_timing=False,
            fast_pipeline=True,
            build_trade_segments=False,
            clear_outputs=False,
            plot_net_value=False,
            quiet=True,
            compute_metrics=False,
        ),
        backtest=SimpleNamespace(default_stock_code="000001.SZ"),
        portfolio=SimpleNamespace(engine="legacy"),
        strategy=SimpleNamespace(module="strategies.builtin.breakout_20"),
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


def _make_store():
    return SimpleNamespace(
        signals=SimpleNamespace(backtest_summary_df=None),
        portfolio=SimpleNamespace(merged_net_value_df=None),
    )


def _make_risk_cfg():
    return SimpleNamespace(enabled=False)


def _common_patches():
    return [
        patch("backtest.portfolio_runner.require_store", side_effect=lambda store, name=None: store),
        patch("backtest.portfolio_runner.write_strategy_spec", return_value=None),
    ]


def test_curve_mode_runs_portfolio_net_value_pipeline():
    cfg = _make_cfg(mode="curve")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    store = _make_store()
    seen = {"compute_override": None}

    def _fake_backtest_all_stocks(*args, **kwargs):
        seen["compute_override"] = kwargs.get("compute_metrics_override")
        return [{"stock_code": "000001.SZ"}]

    top10_df = pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["000001.SZ"], "direction": ["buy"]})
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]
    merged_df = pd.DataFrame({"trade_date": trade_days, "sum_net_value": [1.0, 1.1]})

    patches = _common_patches() + [
        patch("backtest.portfolio_runner.backtest_all_stocks", side_effect=_fake_backtest_all_stocks),
        patch("backtest.portfolio_runner.save_signal_data", return_value=(top10_df, trade_days)),
        patch("backtest.portfolio_runner.build_trade_segments", return_value={"df_1_1": pd.DataFrame()}),
        patch("backtest.portfolio_runner.merge_net_value_from_trading_dfs", return_value=merged_df),
    ]
    for p in patches:
        p.start()
    try:
        out = run_portfolio_backtest(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            store=store,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert seen["compute_override"] is False
    assert isinstance(out, pd.DataFrame)
    assert "sum_net_value" in out.columns


def test_assess_mode_only_runs_stock_assessment():
    cfg = _make_cfg(mode="assess")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    store = _make_store()
    seen = {
        "compute_override": None,
        "save_signal_data_called": False,
        "build_trade_segments_called": False,
    }

    def _fake_backtest_all_stocks(*args, **kwargs):
        seen["compute_override"] = kwargs.get("compute_metrics_override")
        return [{"stock_code": "000001.SZ"}]

    top10_df = pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")], "stock_code": ["000001.SZ"], "direction": ["buy"]})
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]

    def _fake_save_signal_data(*args, **kwargs):
        seen["save_signal_data_called"] = True
        return top10_df, trade_days

    def _fake_build_trade_segments(*args, **kwargs):
        seen["build_trade_segments_called"] = True
        return {"df_1_1": pd.DataFrame()}

    patches = _common_patches() + [
        patch("backtest.portfolio_runner.backtest_all_stocks", side_effect=_fake_backtest_all_stocks),
        patch("backtest.portfolio_runner.save_signal_data", side_effect=_fake_save_signal_data),
        patch("backtest.portfolio_runner.build_trade_segments", side_effect=_fake_build_trade_segments),
        patch(
            "backtest.portfolio_runner.build_assess_summary",
            return_value=pd.DataFrame(
                [
                    {
                        "评估股票数": 1,
                        "交易笔数": 0,
                        "收益率为正的交易笔数": 0,
                        "收益率为负的交易笔数": 0,
                        "单笔平均收益率*交易笔数": 0.0,
                    }
                ]
            ),
        ),
    ]
    for p in patches:
        p.start()
    try:
        out = run_portfolio_backtest(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            store=store,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert seen["compute_override"] is False
    assert seen["save_signal_data_called"] is True
    assert seen["build_trade_segments_called"] is True
    assert isinstance(out, pd.DataFrame)
    assert "交易笔数" in out.columns


def test_single_mode_runs_backtest_one_stock_only():
    cfg = _make_cfg(mode="single")
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    store = _make_store()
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
        patch("backtest.portfolio_runner.backtest_all_stocks", side_effect=AssertionError("single mode should not call backtest_all_stocks")),
    ]
    for p in patches:
        p.start()
    try:
        out = run_portfolio_backtest(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            store=store,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert isinstance(out, pd.DataFrame)
    assert "sum_net_value" in out.columns
    assert len(out) == 2
    assert seen["return_payload"] is True


def test_single_mode_plots_single_stock_outputs_when_enabled():
    cfg = _make_cfg(mode="single")
    cfg.run.plot_net_value = True
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = _make_risk_cfg()
    store = _make_store()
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
        out = run_portfolio_backtest(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            store=store,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
    finally:
        for p in reversed(patches):
            p.stop()

    assert isinstance(out, pd.DataFrame)
    assert seen["plot_called"] is True
