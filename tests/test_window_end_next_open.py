from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.broker.runner import run_broker_portfolio
from backtest.allocation.allocator import build_trade_segments
from config import get_config
from core.global_store import create_store
from core.strategy_spec import get_strategy_spec, set_strategy_module
from core.execution_policy import get_execution_policy
from strategies.base import BaseStrategy


class AllocatorStrategy(BaseStrategy):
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


class BrokerStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["stock_code"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }

    def trade_function(self, df):
        return df


@contextmanager
def _with_env(*, engine: str):
    keys = [
        "FAST_PIPELINE",
        "RUN_QUIET",
        "COMPUTE_METRICS",
        "PLOT_NET_VALUE",
        "N_JOBS",
        "STATE_MACHINE_JIT",
        "NET_VALUE_JIT",
        "CLEAR_OUTPUTS",
        "PORTFOLIO_ENGINE",
        "PORTFOLIO_POSITION_SIZE_METHOD",
        "PORTFOLIO_MAX_POSITIONS",
        "PORTFOLIO_CASH_BUFFER_PCT",
        "PORTFOLIO_INITIAL_CAPITAL",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT",
        "PORTFOLIO_MAX_GROSS_EXPOSURE",
        "PORTFOLIO_ALLOW_PARTIAL_FILL",
        "PORTFOLIO_LOT_SIZE",
        "TC_ENABLE",
        "TC_NO_TRADE_DAY",
        "TC_LIMIT_ENABLE",
        "TC_VOLUME_LIMIT",
        "TC_REQUIRE_NEXT_BAR",
        "EXEC_BUY_TIMING",
        "EXEC_SELL_TIMING",
        "EXEC_SHIFT_T1",
        "EXEC_ALLOW_INTRADAY",
    ]
    old = {k: os.environ.get(k) for k in keys}
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["RUN_QUIET"] = "1"
    os.environ["COMPUTE_METRICS"] = "0"
    os.environ["PLOT_NET_VALUE"] = "0"
    os.environ["N_JOBS"] = "1"
    os.environ["STATE_MACHINE_JIT"] = "0"
    os.environ["NET_VALUE_JIT"] = "0"
    os.environ["CLEAR_OUTPUTS"] = "0"
    os.environ["PORTFOLIO_ENGINE"] = engine
    os.environ["PORTFOLIO_POSITION_SIZE_METHOD"] = "equal"
    os.environ["PORTFOLIO_MAX_POSITIONS"] = "1"
    os.environ["PORTFOLIO_CASH_BUFFER_PCT"] = "0"
    os.environ["PORTFOLIO_INITIAL_CAPITAL"] = "1000"
    os.environ["PORTFOLIO_MAX_SINGLE_POSITION_PCT"] = "1"
    os.environ["PORTFOLIO_MAX_GROSS_EXPOSURE"] = "1"
    os.environ["PORTFOLIO_ALLOW_PARTIAL_FILL"] = "1"
    os.environ["PORTFOLIO_LOT_SIZE"] = "1"
    os.environ["TC_ENABLE"] = "0"
    os.environ["TC_NO_TRADE_DAY"] = "0"
    os.environ["TC_LIMIT_ENABLE"] = "0"
    os.environ["TC_VOLUME_LIMIT"] = "0"
    os.environ["TC_REQUIRE_NEXT_BAR"] = "1"
    os.environ["EXEC_BUY_TIMING"] = "next_open"
    os.environ["EXEC_SELL_TIMING"] = "signal_close"
    os.environ["EXEC_SHIFT_T1"] = "0"
    os.environ["EXEC_ALLOW_INTRADAY"] = "0"
    get_config(reload=True)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


def test_allocator_filters_window_end_signals_for_next_open():
    with _with_env(engine="legacy"):
        store = create_store()
        set_strategy_module(AllocatorStrategy())

        d0 = pd.Timestamp("2025-02-26")
        d1 = pd.Timestamp("2025-02-27")
        d2 = pd.Timestamp("2025-02-28")
        trade_days = [d0, d1, d2]

        signal_df = pd.DataFrame(
            {
                "trade_date": [d0, d2],
                "stock_code": ["AAA.SZ", "BBB.SZ"],
                "direction": ["buy", "buy"],
                "score": [1.0, 1.0],
            }
        )

        store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * 3,
                "open": [10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "sell", ""],
            }
        )
        store.prices.stock_data_dict["BBB.SZ"] = pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * 3,
                "open": [20.0, 20.0, 20.0],
                "high": [20.0, 20.0, 20.0],
                "low": [20.0, 20.0, 20.0],
                "close": [20.0, 20.0, 20.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["", "", "buy"],
            }
        )

        with patch("backtest.allocation.allocator.log_warn") as warn_mock:
            cfg = get_config()
            spec = get_strategy_spec()
            policy = get_execution_policy(cfg)
            out = build_trade_segments(
                store=store,
                signal_df=signal_df,
                trade_days=trade_days,
                trade_func=lambda df: df,
                execution_policy=policy,
                cfg=cfg,
                spec=spec,
            )

        warn_msgs = [str(args[0]) for args, _kwargs in warn_mock.call_args_list if args]
        assert any("窗口末日信号无法 next_open 执行" in msg and "已过滤 1 条" in msg for msg in warn_msgs)

        df_out = out["df_1_1"]
        assert "AAA.SZ" in df_out["stock_code"].astype(str).tolist()
        assert "BBB.SZ" not in df_out["stock_code"].astype(str).tolist()


def test_broker_filters_window_end_signals_and_returns_flat_curve():
    with _with_env(engine="broker"):
        store = create_store()
        set_strategy_module(BrokerStrategy())

        d0 = pd.Timestamp("2025-02-27")
        d1 = pd.Timestamp("2025-02-28")
        trade_days = [d0, d1]
        signal_df = pd.DataFrame(
            {
                "trade_date": [d1],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
            }
        )
        store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * 2,
                "open": [10.0, 10.0],
                "high": [10.0, 10.0],
                "low": [10.0, 10.0],
                "close": [10.0, 10.0],
                "volume": [1000.0, 1000.0],
                "direction": ["", "buy"],
            }
        )

        with patch("backtest.broker.runner.log_warn") as warn_mock:
            cfg = get_config()
            spec = get_strategy_spec()
            policy = get_execution_policy(cfg)
            out = run_broker_portfolio(
                signal_df,
                trade_days,
                store=store,
                logger=None,
                cfg=cfg,
                spec=spec,
                execution_policy=policy,
            )

        warn_msgs = [str(args[0]) for args, _kwargs in warn_mock.call_args_list if args]
        assert any("broker 窗口末日信号无法 next_open 执行" in msg and "已过滤 1 条" in msg for msg in warn_msgs)
        assert any("无可执行交易计划" in msg for msg in warn_msgs)

        assert len(out) == 2
        assert (out["net_value"] == 1.0).all()
        assert (out["sum_net_value"] == 1.0).all()
        assert (out["position_value"] == 0.0).all()
        assert store.portfolio.portfolio_orders_df is not None
        assert store.portfolio.portfolio_orders_df.empty
        assert store.portfolio.portfolio_fills_df is not None
        assert store.portfolio.portfolio_fills_df.empty

