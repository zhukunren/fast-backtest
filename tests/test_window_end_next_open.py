from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from tests_support import temporary_env

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.broker.runner import run_broker_portfolio
from backtest.allocation.allocator import build_trade_segments
from backtest.netvalue.positions import (
    add_position_and_returns_cash,
    add_position_and_returns_close_auto,
    build_position_and_returns_cash_result,
    build_position_and_returns_close_result,
)
from backtest.pipeline_result import AllocationBuildResult
from config import get_config
from core.strategy_spec import get_strategy_spec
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
def _with_env(*, engine: str, sell_timing: str = "signal_close", tc_enable: str = "0", no_trade_day: str = "0"):
    with temporary_env(
        {
            "FAST_PIPELINE": "1",
            "RUN_QUIET": "1",
            "COMPUTE_METRICS": "0",
            "PLOT_NET_VALUE": "0",
            "N_JOBS": "1",
            "STATE_MACHINE_JIT": "0",
            "NET_VALUE_JIT": "0",
            "CLEAR_OUTPUTS": "0",
            "PORTFOLIO_ENGINE": engine,
            "PORTFOLIO_POSITION_SIZE_METHOD": "equal",
            "PORTFOLIO_MAX_POSITIONS": "1",
            "PORTFOLIO_CASH_BUFFER_PCT": "0",
            "PORTFOLIO_INITIAL_CAPITAL": "1000",
            "PORTFOLIO_MAX_SINGLE_POSITION_PCT": "1",
            "PORTFOLIO_MAX_GROSS_EXPOSURE": "1",
            "PORTFOLIO_ALLOW_PARTIAL_FILL": "1",
            "PORTFOLIO_LOT_SIZE": "1",
            "TC_ENABLE": tc_enable,
            "TC_NO_TRADE_DAY": no_trade_day,
            "TC_LIMIT_ENABLE": "0",
            "TC_VOLUME_LIMIT": "0",
            "TC_REQUIRE_NEXT_BAR": "1",
            "EXEC_BUY_TIMING": "next_open",
            "EXEC_SELL_TIMING": sell_timing,
            "EXEC_SHIFT_T1": "0",
            "EXEC_ALLOW_INTRADAY": "0",
        }
    ):
        yield


def test_allocator_filters_window_end_signals_for_next_open():
    with _with_env(engine="legacy"):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = AllocatorStrategy()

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

        price_frames["AAA.SZ"] = pd.DataFrame(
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
        price_frames["BBB.SZ"] = pd.DataFrame(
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
            spec = get_strategy_spec(module=strategy)
            policy = get_execution_policy(cfg)
            out = build_trade_segments(
                price_frames=price_frames,
                signal_df=signal_df,
                trade_days=trade_days,
                trade_func=lambda df: df,
                execution_policy=policy,
                cfg=cfg,
                spec=spec,
            )

        warn_msgs = [str(args[0]) for args, _kwargs in warn_mock.call_args_list if args]
        assert any("窗口末日信号无法 next_open 执行" in msg and "已过滤 1 条" in msg for msg in warn_msgs)

        assert isinstance(out, AllocationBuildResult)
        df_out = out.trading_dfs["df_1_1"]
        assert "AAA.SZ" in df_out["stock_code"].astype(str).tolist()
        assert "BBB.SZ" not in df_out["stock_code"].astype(str).tolist()


def test_allocator_preserves_full_trade_window_for_next_open():
    with _with_env(engine="legacy"):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = AllocatorStrategy()

        d0 = pd.Timestamp("2025-02-25")
        d1 = pd.Timestamp("2025-02-26")
        d2 = pd.Timestamp("2025-02-27")
        d3 = pd.Timestamp("2025-02-28")
        trade_days = [d0, d1, d2, d3]

        signal_df = pd.DataFrame(
            {
                "trade_date": [d0],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        )
        price_frames["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0, 10.5, 10.2, 10.1],
                "high": [10.6, 10.8, 10.4, 10.3],
                "low": [9.9, 10.2, 10.0, 10.0],
                "close": [10.4, 10.3, 10.1, 10.2],
                "volume": [1000.0, 1100.0, 1200.0, 1300.0],
                "direction": ["buy", "", "sell", ""],
            }
        )

        with patch("backtest.allocation.allocator.log_warn") as warn_mock:
            cfg = get_config()
            spec = get_strategy_spec(module=strategy)
            policy = get_execution_policy(cfg)
            out = build_trade_segments(
                price_frames=price_frames,
                signal_df=signal_df,
                trade_days=trade_days,
                trade_func=lambda df: df,
                execution_policy=policy,
                cfg=cfg,
                spec=spec,
            )

        assert isinstance(out, AllocationBuildResult)
        df_out = out.trading_dfs["df_1_1"]
        warn_msgs = [str(args[0]) for args, _kwargs in warn_mock.call_args_list if args]
        assert not any("窗口末日信号无法 next_open 执行" in msg for msg in warn_msgs)
        assert pd.to_datetime(df_out["trade_date"]).tolist() == [d0, d1, d2, d3]
        assert df_out.loc[0, "stock_code"] == "AAA.SZ"
        assert df_out.loc[2, "stock_code"] == "AAA.SZ"
        assert pd.isna(df_out.loc[3, "stock_code"])


def test_allocator_filters_missing_volume_as_no_trade_day():
    with _with_env(engine="legacy", no_trade_day="1"):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = AllocatorStrategy()

        d0 = pd.Timestamp("2025-02-25")
        d1 = pd.Timestamp("2025-02-26")
        d2 = pd.Timestamp("2025-02-27")
        trade_days = [d0, d1, d2]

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
                "stock_code": ["AAA.SZ"] * 3,
                "open": [10.0, 10.5, 10.2],
                "high": [10.6, 10.8, 10.4],
                "low": [9.9, 10.2, 10.0],
                "close": [10.4, 10.3, 10.1],
                "direction": ["buy", "", "sell"],
            }
        )
        price_frames["BBB.SZ"] = pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * 3,
                "open": [20.0, 20.0, 20.0],
                "high": [20.0, 20.0, 20.0],
                "low": [20.0, 20.0, 20.0],
                "close": [20.0, 20.0, 20.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["", "buy", ""],
            }
        )

        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        out = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

        assert isinstance(out, AllocationBuildResult)
        df_out = out.trading_dfs["df_1_1"]
        assert pd.to_datetime(df_out["trade_date"]).tolist() == [d0, d1, d2]
        assert pd.isna(df_out.loc[0, "stock_code"])
        assert df_out.loc[1, "stock_code"] == "BBB.SZ"
        assert df_out.loc[2, "stock_code"] == "BBB.SZ"


def test_legacy_next_open_forces_final_exit():
    with _with_env(engine="legacy", sell_timing="next_open", tc_enable="1"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-01", periods=4, freq="D"),
                "open": [10.0, 11.0, 12.0, 13.0],
                "close": [11.0, 12.0, 13.0, 14.0],
                "direction": ["buy", "", "", ""],
            }
        )

        accounting = build_position_and_returns_close_result(
            df,
            execution_policy=policy,
            cfg=cfg,
        )
        out = accounting.frame

        assert int(out["position"].iloc[-1]) == 0
        assert float(out["sell_price"].iloc[-1]) == float(out["close"].iloc[-1])
        assert float(out["net_value"].iloc[-1]) < (14.0 / 11.0)
        assert accounting.cost_summary is not None
        assert accounting.cost_summary["buy_cnt"] == 1
        assert accounting.cost_summary["sell_cnt"] == 1


def test_slot_next_open_forces_final_exit():
    with _with_env(engine="slot", sell_timing="next_open", tc_enable="1"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-01", periods=4, freq="D"),
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0, 11.0, 12.0, 13.0],
                "high": [11.0, 12.0, 13.0, 14.0],
                "low": [9.5, 10.5, 11.5, 12.5],
                "close": [11.0, 12.0, 13.0, 14.0],
                "volume": [1000.0, 1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", "", ""],
            }
        )

        accounting = build_position_and_returns_cash_result(
            df,
            initial_capital=1000.0,
            execution_policy=policy,
            cfg=cfg,
        )
        out = accounting.frame

        assert int(out["position"].iloc[-1]) == 0
        assert int(out["shares"].iloc[-1]) == 0
        assert pd.notna(out["sell_price"].iloc[-1])
        assert accounting.cost_summary is not None
        assert accounting.cost_summary["buy_cnt"] == 1
        assert accounting.cost_summary["sell_cnt"] == 1


def test_slot_next_open_sell_uses_following_open_from_allocator_segment():
    with _with_env(engine="slot", sell_timing="next_open", tc_enable="0"):
        strategy = AllocatorStrategy()
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        trade_days = pd.date_range("2025-02-25", periods=4, freq="D")
        signal_df = pd.DataFrame(
            {
                "trade_date": [trade_days[0]],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        )
        price_frames = {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": trade_days,
                    "stock_code": ["AAA.SZ"] * 4,
                    "open": [10.0, 20.0, 30.0, 40.0],
                    "high": [10.0, 20.0, 30.0, 40.0],
                    "low": [10.0, 20.0, 30.0, 40.0],
                    "close": [10.0, 20.0, 30.0, 40.0],
                    "volume": [1000.0, 1000.0, 1000.0, 1000.0],
                    "direction": ["buy", "", "sell", ""],
                }
            )
        }

        allocation = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=list(trade_days),
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )
        out = add_position_and_returns_cash(
            allocation.trading_dfs["df_1_1"],
            initial_capital=1000.0,
            execution_policy=policy,
            cfg=cfg,
        )

        assert pd.to_datetime(allocation.trading_dfs["df_1_1"]["trade_date"]).tolist() == list(trade_days)
        assert float(out["sell_price"].dropna().iloc[-1]) == 40.0
        assert int(out["shares"].iloc[-1]) == 0


def test_allocator_forces_signal_close_exit_at_window_end_with_later_prices():
    with _with_env(engine="legacy", sell_timing="signal_close", tc_enable="0"):
        strategy = AllocatorStrategy()
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        trade_days = pd.to_datetime(["2025-02-25", "2025-02-26"])
        signal_df = pd.DataFrame(
            {
                "trade_date": [trade_days[0]],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        )
        price_frames = {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2025-02-25", "2025-02-26", "2025-02-27"]),
                    "stock_code": ["AAA.SZ"] * 3,
                    "open": [10.0, 11.0, 12.0],
                    "high": [10.0, 12.0, 13.0],
                    "low": [10.0, 10.5, 11.5],
                    "close": [10.0, 12.0, 13.0],
                    "volume": [1000.0, 1000.0, 1000.0],
                    "direction": ["buy", "", ""],
                }
            )
        }

        allocation = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=list(trade_days),
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )
        df_out = allocation.trading_dfs["df_1_1"]
        out = add_position_and_returns_close_auto(df_out, execution_policy=policy, cfg=cfg)

        assert pd.to_datetime(df_out["trade_date"]).tolist() == list(trade_days)
        assert df_out["direction"].tolist() == ["buy", "sell"]
        assert int(out["position"].iloc[-1]) == 0
        assert float(out["buy_price"].iloc[-1]) == 11.0
        assert float(out["sell_price"].iloc[-1]) == 12.0
        assert abs(float(out["trade_return"].iloc[-1]) - (12.0 / 11.0 - 1.0)) < 1e-12


def test_broker_filters_window_end_signals_and_returns_flat_curve():
    with _with_env(engine="broker"):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = BrokerStrategy()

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
        price_frames["AAA.SZ"] = pd.DataFrame(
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
            spec = get_strategy_spec(module=strategy)
            policy = get_execution_policy(cfg)
            result = run_broker_portfolio(
                signal_df,
                trade_days,
                price_frames=price_frames,
                logger=None,
                cfg=cfg,
                spec=spec,
                execution_policy=policy,
            )

        warn_msgs = [str(args[0]) for args, _kwargs in warn_mock.call_args_list if args]
        assert any("broker 窗口末日信号无法 next_open 执行" in msg and "已过滤 1 条" in msg for msg in warn_msgs)
        assert any("无可执行交易计划" in msg for msg in warn_msgs)

        out = result.merged_df
        assert len(out) == 2
        assert (out["net_value"] == 1.0).all()
        assert (out["sum_net_value"] == 1.0).all()
        assert (out["position_value"] == 0.0).all()
        assert result.orders_df is not None
        assert result.orders_df.empty
        assert result.fills_df is not None
        assert result.fills_df.empty

