from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.allocator import build_trade_segments
from backtest.evaluation.trade_segment_summary import build_trade_segments_from_processed_df
from backtest.netvalue.merge import merge_net_value_from_trading_dfs
from backtest.netvalue.positions import add_position_and_returns_cash
from config import get_config
from core.execution_policy import get_execution_policy
from core.global_store import create_store
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec, set_strategy_module
from strategies.base import BaseStrategy


class RegressionStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }

    def trade_function(self, df):
        return df


@contextmanager
def _with_env(**overrides: str):
    defaults = {
        "FAST_PIPELINE": "1",
        "RUN_QUIET": "1",
        "CLEAR_OUTPUTS": "0",
        "PORTFOLIO_ENGINE": "slot",
        "PORTFOLIO_LOT_SIZE": "1",
        "PORTFOLIO_ALLOW_PARTIAL_FILL": "1",
        "PORTFOLIO_CASH_BUFFER_PCT": "0",
        "PORTFOLIO_INITIAL_CAPITAL": "1000",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT": "1",
        "PORTFOLIO_MAX_GROSS_EXPOSURE": "1",
        "TC_ENABLE": "0",
        "TC_COMMISSION_RATE": "0",
        "TC_MIN_COMMISSION": "0",
        "TC_STAMP_DUTY_RATE": "0",
        "TC_SLIPPAGE_BPS": "0",
        "TC_NO_TRADE_DAY": "0",
        "TC_LIMIT_ENABLE": "0",
        "TC_VOLUME_LIMIT": "0",
        "TC_MAX_PARTICIPATION": "1.0",
        "TC_REQUIRE_NEXT_BAR": "0",
        "EXEC_BUY_TIMING": "next_open",
        "EXEC_SELL_TIMING": "signal_close",
        "EXEC_SHIFT_T1": "0",
        "EXEC_ALLOW_INTRADAY": "0",
        "STATE_MACHINE_JIT": "0",
        "NET_VALUE_JIT": "0",
        "N_JOBS": "1",
    }
    defaults.update({k: str(v) for k, v in overrides.items()})
    old = {k: os.environ.get(k) for k in defaults}
    for key, value in defaults.items():
        os.environ[key] = value
    get_config(reload=True)
    try:
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_config(reload=True)


def test_slot_partial_fill_uses_max_affordable_quantity():
    with _with_env(
        TC_ENABLE="1",
        TC_COMMISSION_RATE="0.1",
        TC_MIN_COMMISSION="0",
    ):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ"] * 3,
                "open": [1.0, 1.0, 1.0],
                "high": [1.0, 1.0, 1.0],
                "low": [1.0, 1.0, 1.0],
                "close": [1.0, 1.0, 1.0],
                "volume": [10000.0, 10000.0, 10000.0],
                "direction": ["buy", "", ""],
            }
        )

        out = add_position_and_returns_cash(
            df,
            initial_capital=1000.0,
            execution_policy=policy,
            cfg=cfg,
        )

    assert int(out["shares"].iloc[1]) == 909
    assert abs(float(out["cash"].iloc[1]) - 0.1) < 1e-12


def test_slot_trade_return_aggregates_partial_sell_roundtrip():
    with _with_env(
        PORTFOLIO_INITIAL_CAPITAL="100",
        TC_VOLUME_LIMIT="1",
        TC_MAX_PARTICIPATION="0.5",
    ):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0, 10.0, 10.0, 20.0],
                "high": [10.0, 10.0, 10.0, 20.0],
                "low": [10.0, 10.0, 10.0, 20.0],
                "close": [10.0, 10.0, 10.0, 20.0],
                "volume": [1000.0, 20.0, 10.0, 10.0],
                "direction": ["buy", "", "sell", ""],
            }
        )

        out = add_position_and_returns_cash(
            df,
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
        )

    assert abs(float(out["net_value"].iloc[-1]) - 1.5) < 1e-12
    assert abs(float(out["trade_return"].iloc[-1]) - 0.5) < 1e-12


def test_slot_trade_summary_marks_open_remainder_to_market_at_window_end():
    with _with_env(
        PORTFOLIO_INITIAL_CAPITAL="100",
        TC_VOLUME_LIMIT="1",
        TC_MAX_PARTICIPATION="0.5",
    ):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0, 10.0, 20.0, 10.0],
                "high": [10.0, 10.0, 20.0, 10.0],
                "low": [10.0, 10.0, 20.0, 10.0],
                "close": [10.0, 10.0, 20.0, 10.0],
                "volume": [1000.0, 20.0, 10.0, 0.0],
                "direction": ["buy", "", "sell", ""],
            }
        )

        out = add_position_and_returns_cash(
            df,
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
        )
        trades = build_trade_segments_from_processed_df(out)

    assert abs(float(out["net_value"].iloc[-1]) - 1.5) < 1e-12
    assert abs(float(out["trade_return"].iloc[-1]) - 0.5) < 1e-12
    assert len(trades) == 1
    assert pd.Timestamp(trades.loc[0, "买入日"]) == pd.Timestamp("2024-01-02")
    assert pd.Timestamp(trades.loc[0, "卖出日"]) == pd.Timestamp("2024-01-04")
    assert abs(float(trades.loc[0, "盈亏"]) - 0.5) < 1e-12


def test_allocator_caps_segments_within_explicit_trade_window():
    with _with_env(PORTFOLIO_ENGINE="legacy", TC_REQUIRE_NEXT_BAR="1"):
        set_strategy_module(RegressionStrategy())
        store = create_store()
        cfg = get_config()
        spec = get_strategy_spec()
        risk_cfg = get_strategy_risk_config()
        policy = get_execution_policy(cfg)

        trade_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tolist()
        signal_df = pd.DataFrame(
            {
                "trade_date": [trade_days[0]],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        )
        price_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"])
        store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": price_days,
                "stock_code": ["AAA.SZ"] * len(price_days),
                "open": [10.0] * len(price_days),
                "high": [10.0] * len(price_days),
                "low": [10.0] * len(price_days),
                "close": [10.0] * len(price_days),
                "volume": [1000.0] * len(price_days),
                "direction": ["buy", "", "", "", "sell"],
            }
        )

        trading_dfs = build_trade_segments(
            store=store,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

        df_out = trading_dfs["df_1_1"]
        assert pd.to_datetime(df_out["trade_date"]).tolist() == trade_days

        merged = merge_net_value_from_trading_dfs(
            trading_dfs,
            store=store,
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )

    assert pd.to_datetime(merged["trade_date"]).tolist() == trade_days
