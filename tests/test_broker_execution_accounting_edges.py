from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.panel_native_fixtures import (
    run_broker_portfolio_from_frames as run_broker_portfolio,
)
from backtest.evaluation.assess import load_assess_broker_fills
from tests_support.broker_fixtures import (
    make_broker_cfg as _make_cfg,
    make_broker_spec as _make_spec,
    make_execution_policy as _make_policy,
)
from trading.market_rules import limit_price


pytestmark = pytest.mark.integration


def test_broker_signal_close_limit_locked_sell_retries_on_next_open(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.trade_constraints.enable_limit = True
    spec = _make_spec()
    policy = _make_policy(sell_timing="signal_close")

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    prev_close = 11.6
    limit_down_close = limit_price(prev_close, 0.098, side="down")
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 11.0, limit_down_close, 10.5],
                "high": [10.5, 11.8, limit_down_close, 10.9],
                "low": [9.8, 10.8, limit_down_close, 10.2],
                "close": [10.2, 11.6, limit_down_close, 10.7],
                "volume": [1000.0, 1200.0, 1300.0, 1400.0],
                "direction": ["buy", "", "sell", ""],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    sell_fills = fills.loc[fills["side"].astype(str).str.lower().eq("sell")].copy()
    assert len(sell_fills) == 1
    sell_row = sell_fills.iloc[0]
    assert pd.Timestamp(sell_row["trade_date"]).normalize() == d3
    assert float(sell_row["price"]) == 10.5
    assert not bool(
        pd.to_datetime(sell_fills["trade_date"], errors="coerce").dt.normalize().eq(d2).any()
    ), "limit-locked signal_close day should not produce a same-day sell fill"


def test_broker_signal_close_no_trade_day_sell_retries_on_next_open(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    spec = _make_spec()
    policy = _make_policy(sell_timing="signal_close")

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 11.0, 12.0, 20.0],
                "high": [10.5, 11.8, 12.0, 20.6],
                "low": [9.8, 10.8, 12.0, 19.8],
                "close": [10.2, 11.6, 12.0, 20.4],
                "volume": [1000.0, 1200.0, 0.0, 1500.0],
                "direction": ["buy", "", "sell", ""],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    sell_fills = fills.loc[fills["side"].astype(str).str.lower().eq("sell")].copy()
    assert len(sell_fills) == 1
    sell_row = sell_fills.iloc[0]
    assert pd.Timestamp(sell_row["trade_date"]).normalize() == d3
    assert float(sell_row["price"]) == 20.0
    assert not bool(
        pd.to_datetime(sell_fills["trade_date"], errors="coerce").dt.normalize().eq(d2).any()
    ), "no-trade signal_close day should not produce a same-day sell fill"


def test_broker_signal_close_proceeds_do_not_fund_same_day_open_entry(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.portfolio.initial_capital = 100.0
    cfg.portfolio.max_positions = 2
    cfg.portfolio.force_close_mode = "mark_to_market"
    spec = _make_spec()
    policy = _make_policy(sell_timing="signal_close")

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d1],
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 100.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 100.0, 10.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "", "sell", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0] * len(trade_days),
                "high": [10.0] * len(trade_days),
                "low": [10.0] * len(trade_days),
                "close": [10.0] * len(trade_days),
                "volume": [1000.0] * len(trade_days),
                "direction": ["", "buy", "", ""],
            }
        ),
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    assert not (
        fills["stock_code"].astype(str).eq("BBB.SZ")
        & fills["side"].astype(str).str.lower().eq("buy")
    ).any()
    aaa_sell = fills.loc[
        fills["stock_code"].astype(str).eq("AAA.SZ")
        & fills["side"].astype(str).str.lower().eq("sell")
    ].iloc[0]
    assert pd.Timestamp(aaa_sell["trade_date"]).normalize() == d2
    assert float(aaa_sell["price"]) == 100.0


def test_broker_prefers_execution_day_pre_close_on_adjustment_day(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.portfolio.force_close_mode = "mark_to_market"
    cfg.trade_constraints.enable_limit = True
    spec = _make_spec()
    policy = _make_policy()
    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [20.0, 11.0, 10.0],
                "high": [20.0, 11.0, 10.0],
                "low": [20.0, 11.0, 10.0],
                "close": [20.0, 11.0, 10.0],
                "pre_close": [float("nan"), 10.0, 11.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    assert result.fills_df.empty
    assert result.orders_df["status"].tolist() == ["skipped"]
    assert result.orders_df["reason"].tolist() == ["limit_locked"]


def test_broker_signal_close_proceeds_fund_next_day_open_entry(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.portfolio.initial_capital = 100.0
    cfg.portfolio.max_positions = 2
    cfg.portfolio.force_close_mode = "mark_to_market"
    spec = _make_spec()
    policy = _make_policy(sell_timing="signal_close")

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    d4 = pd.Timestamp("2024-01-08")
    trade_days = [d0, d1, d2, d3, d4]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d2],
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 100.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 100.0, 10.0, 10.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "", "sell", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0] * len(trade_days),
                "high": [10.0] * len(trade_days),
                "low": [10.0] * len(trade_days),
                "close": [10.0] * len(trade_days),
                "volume": [1000.0] * len(trade_days),
                "direction": ["", "", "buy", "", ""],
            }
        ),
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    bbb_buy = fills.loc[
        fills["stock_code"].astype(str).eq("BBB.SZ")
        & fills["side"].astype(str).str.lower().eq("buy")
    ].iloc[0]
    assert pd.Timestamp(bbb_buy["trade_date"]).normalize() == d3
    assert float(bbb_buy["price"]) == 10.0


def test_broker_pending_exit_executes_at_open_before_same_code_close_exit(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.portfolio.initial_capital = 100.0
    cfg.portfolio.max_positions = 1
    cfg.portfolio.max_single_position_pct = 0.75
    cfg.portfolio.force_close_mode = "mark_to_market"
    cfg.trade_constraints.enable_limit = True
    spec = _make_spec()
    policy = SimpleNamespace(
        buy_timing="signal_close",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    first_limit_down = limit_price(10.0, cfg.trade_constraints.limit_down_pct, side="down")
    second_limit_down = limit_price(
        first_limit_down,
        cfg.trade_constraints.limit_down_pct,
        side="down",
    )
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d2],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "buy"],
            "score": [1.0, 1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, first_limit_down, second_limit_down, 8.0],
                "high": [10.0, first_limit_down, second_limit_down, 20.0],
                "low": [10.0, first_limit_down, second_limit_down, 8.0],
                "close": [10.0, first_limit_down, second_limit_down, 20.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "sell", "buy", "sell"],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    sell_fills = fills.loc[fills["side"].astype(str).str.lower().eq("sell")]
    assert len(sell_fills) == 1
    sell_fill = sell_fills.iloc[0]
    assert pd.Timestamp(sell_fill["trade_date"]).normalize() == d3
    assert float(sell_fill["price"]) == 8.0


def test_broker_zero_price_entry_is_skipped_without_zero_division(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.portfolio.initial_capital = 100.0
    cfg.portfolio.force_close_mode = "mark_to_market"
    spec = _make_spec()
    policy = _make_policy(sell_timing="signal_close")

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 0.0, 10.0],
                "high": [10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "", ""],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    assert result.fills_df is not None and result.fills_df.empty
    assert result.merged_df["equity"].tolist() == [100.0, 100.0, 100.0]


def test_broker_zero_price_mark_to_market_keeps_last_valid_quote(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.portfolio.initial_capital = 100.0
    cfg.portfolio.force_close_mode = "mark_to_market"
    spec = _make_spec()
    policy = _make_policy(sell_timing="signal_close")

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 0.0],
                "high": [10.0, 10.0, 0.0],
                "low": [10.0, 10.0, 0.0],
                "close": [10.0, 10.0, 0.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "", ""],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    assert result.merged_df["equity"].tolist() == [100.0, 100.0, 100.0]
    assert result.merged_df["position_value"].tolist() == [0.0, 100.0, 100.0]


def test_broker_risk_control_does_not_zero_out_remaining_positions_after_partial_sell(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=1.0)
    spec = _make_spec()
    policy = _make_policy()
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 1.0, 1.0, 1.0),
        dd_ratios=(1.0, 1.0, 1.0, 1.0),
    )

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d0, d1],
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ"],
            "direction": ["buy", "buy", "sell"],
            "score": [2.0, 1.0, 2.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "sell", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 20.0, 20.0],
                "high": [10.0, 10.0, 20.0, 30.0],
                "low": [10.0, 10.0, 20.0, 20.0],
                "close": [10.0, 10.0, 20.0, 30.0],
                "volume": [1000.0] * len(trade_days),
                "direction": ["buy", "", "", "sell"],
            }
        ),
    }

    baseline = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )
    guarded = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    baseline_nv = baseline.merged_df["sum_net_value"].tolist()
    guarded_nv = guarded.merged_df["sum_net_value"].tolist()
    assert guarded_nv == baseline_nv
    assert abs(float(guarded.merged_df["sum_net_value"].iloc[-1]) - 2.0) < 1e-12
    assert abs(float(guarded.merged_df["daily_return"].iloc[-1]) - (1.0 / 3.0)) < 1e-12


def test_broker_next_open_budget_uses_open_not_close(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=0.6)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]

    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d1],
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 1.0],
        }
    )

    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.0, 5.0, 10.0],
            "high": [10.0, 10.0, 100.0, 10.0],
            "low": [10.0, 10.0, 5.0, 10.0],
            "close": [10.0, 10.0, 100.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "", "sell"],
        }
    )
    price_frames["BBB.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["BBB.SZ"] * 4,
            "open": [10.0, 10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["", "buy", "", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None
    bbb_buy = fills.loc[
        (fills["stock_code"].astype(str) == "BBB.SZ") & (fills["side"].astype(str) == "buy"),
        :,
    ]
    assert not bbb_buy.empty


def test_broker_continuous_topn_same_stock_does_not_rebuy_while_holding(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=0.6)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    trade_days = [d0, d1, d2, d3]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d1],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 2.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.0, 8.0, 9.0],
            "high": [10.0, 10.0, 8.0, 9.0],
            "low": [10.0, 10.0, 8.0, 9.0],
            "close": [10.1, 10.0, 8.0, 9.0],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "buy", "", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    buy_fills = fills.loc[
        (fills["stock_code"].astype(str) == "AAA.SZ") & (fills["side"].astype(str) == "buy"),
        :,
    ]
    assert len(buy_fills) == 1
    assert int(buy_fills.iloc[0]["qty"]) == 60


def test_broker_retries_later_same_stock_signal_after_unfilled_entry(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    cfg.portfolio.force_close_mode = "mark_to_market"
    spec = _make_spec()
    policy = _make_policy()

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    d4 = pd.Timestamp("2024-01-08")
    trade_days = [d0, d1, d2, d3, d4]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d2],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "direction": ["buy", "buy"],
            "score": [1.0, 1.0],
        }
    )
    price_frame = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0] * len(trade_days),
            "high": [10.0] * len(trade_days),
            "low": [10.0] * len(trade_days),
            "close": [10.0] * len(trade_days),
            "volume": [1000.0, 0.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "buy", "", ""],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames={"AAA.SZ": price_frame},
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    buy_fills = result.fills_df.loc[
        (result.fills_df["stock_code"].astype(str) == "AAA.SZ")
        & (result.fills_df["side"].astype(str) == "buy"),
        :,
    ]
    assert len(buy_fills) == 1
    assert pd.Timestamp(buy_fills.iloc[0]["trade_date"]).normalize() == d3
    assert "no_trade_day" in result.orders_df["reason"].astype(str).tolist()


@pytest.mark.parametrize(
    ("allow_intraday", "shift_t1_sell", "sell_day", "sell_price"),
    [
        (False, False, "2024-01-08", 9.0),
        (False, True, "2024-01-08", 9.0),
        (True, True, "2024-01-08", 9.0),
        (True, False, "2024-01-05", 11.0),
    ],
)
def test_broker_retry_entry_respects_actual_fill_settlement(
    tmp_path: Path,
    allow_intraday: bool,
    shift_t1_sell: bool,
    sell_day: str,
    sell_price: float,
) -> None:
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    cfg.portfolio.force_close_mode = "mark_to_market"
    policy = _make_policy(
        allow_intraday=allow_intraday,
        shift_t1_sell=shift_t1_sell,
        sell_timing="signal_close",
    )
    trade_days = pd.to_datetime(["2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"])
    signal_df = pd.DataFrame(
        {
            "trade_date": trade_days[:2],
            "stock_code": ["000001.SZ"] * 2,
            "score": [1.0, 1.0],
        }
    )
    price_frame = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["000001.SZ"] * 4,
            "open": [10.0, 10.0, 10.0, 9.0],
            "high": [10.0, 10.0, 11.0, 9.0],
            "low": [10.0, 10.0, 10.0, 9.0],
            "close": [10.0, 10.0, 11.0, 9.0],
            "volume": [1000.0, 0.0, 1000.0, 1000.0],
            "direction": ["buy", "buy", "sell", ""],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames={"000001.SZ": price_frame},
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills["side"].tolist() == ["buy", "sell"]
    assert pd.to_datetime(fills["trade_date"]).tolist() == [trade_days[2], pd.Timestamp(sell_day)]
    assert fills["qty"].tolist() == [100, 100]
    assert fills["price"].tolist() == [10.0, sell_price]
    assert float(result.merged_df["net_value"].iloc[-1]) == pytest.approx(sell_price / 10.0)
    reasons = result.orders_df["reason"].astype(str).tolist()
    assert "no_trade_day" in reasons
    assert ("t_plus_one" in reasons) == (shift_t1_sell or not allow_intraday)


def test_assess_broker_uses_in_memory_empty_fills_when_stale_file_exists(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    spec = _make_spec()
    policy = _make_policy()

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    trade_days = [d0, d1]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    stale_path = cfg.paths.net_value_unique_date / "portfolio_fills.csv"
    pd.DataFrame(
        [
            {
                "order_id": "order_old",
                "trade_date": "2024-01-01",
                "stock_code": "OLD.SZ",
                "side": "buy",
                "qty": 1,
                "price": 1.0,
            }
        ]
    ).to_csv(stale_path, index=False)
    price_frame = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0],
            "high": [10.0, 10.0],
            "low": [10.0, 10.0],
            "close": [10.0, 10.0],
            "volume": [1000.0, 0.0],
            "direction": ["buy", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames={"AAA.SZ": price_frame},
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )
    fills = load_assess_broker_fills(fills_df=result.fills_df)
    assert isinstance(fills, pd.DataFrame)
    assert fills.empty
