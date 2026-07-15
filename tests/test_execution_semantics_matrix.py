from __future__ import annotations

from contextlib import contextmanager

import pandas as pd
import pytest

from tests_support import temporary_env

from backtest.allocation.allocator import build_trade_segments
from backtest.allocation.segment import build_trade_windows_from_signals
from backtest.broker.runner import run_broker_portfolio
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from config import get_config
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from strategies.base import BaseStrategy


class MatrixStrategy(BaseStrategy):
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
def _matrix_env(*, engine: str, buy_timing: str, sell_timing: str):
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
            "TC_ENABLE": "0",
            "TC_NO_TRADE_DAY": "0",
            "TC_LIMIT_ENABLE": "0",
            "TC_VOLUME_LIMIT": "0",
            "TC_REQUIRE_NEXT_BAR": "1",
            "EXEC_BUY_TIMING": buy_timing,
            "EXEC_SELL_TIMING": sell_timing,
            "EXEC_SHIFT_T1": "0",
            "EXEC_ALLOW_INTRADAY": "0",
        }
    ):
        yield


def _price_frame() -> pd.DataFrame:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"])
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["AAA.SZ"] * len(dates),
            "open": [10.0, 11.0, 15.0, 20.0],
            "high": [10.0, 12.0, 18.0, 21.0],
            "low": [10.0, 10.5, 14.5, 19.5],
            "close": [10.0, 12.0, 18.0, 21.0],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell", ""],
        }
    )


def _signal_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )


def _slot_final_net_value(*, buy_timing: str, sell_timing: str) -> float:
    with _matrix_env(engine="slot", buy_timing=buy_timing, sell_timing=sell_timing):
        strategy = MatrixStrategy()
        cfg = get_config(reload=True)
        spec = get_strategy_spec(module=strategy)
        risk_cfg = get_strategy_risk_config(module=strategy)
        policy = get_execution_policy(cfg)
        price_frames = {"AAA.SZ": _price_frame()}
        trade_days = pd.DatetimeIndex(price_frames["AAA.SZ"]["trade_date"])
        allocation = build_trade_segments(
            signal_df=_signal_df(),
            price_frames=price_frames,
            trade_days=trade_days,
            trade_func=strategy.trade_function,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )
        assert allocation.diagnostics is not None
        merged = merge_net_value_result_from_trading_dfs(
            allocation.trading_dfs,
            accounting_mode="cash",
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        ).merged_df
        return float(merged["sum_net_value"].iloc[-1])


def _broker_final_net_value(*, buy_timing: str, sell_timing: str) -> float:
    with _matrix_env(engine="broker", buy_timing=buy_timing, sell_timing=sell_timing):
        strategy = MatrixStrategy()
        cfg = get_config(reload=True)
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        result = run_broker_portfolio(
            _signal_df(),
            pd.DatetimeIndex(_price_frame()["trade_date"]),
            price_frames={"AAA.SZ": _price_frame()},
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=get_strategy_risk_config(module=strategy),
        )
        assert not result.fills_df.empty
        return float(result.merged_df["sum_net_value"].iloc[-1])


@pytest.mark.parametrize(
    ("buy_timing", "sell_timing", "entry_date", "exit_date", "entry_price", "exit_price", "final_net_value"),
    [
        ("next_open", "signal_close", "2024-01-03", "2024-01-04", 11.0, 18.0, 1.63),
        ("signal_close", "signal_close", "2024-01-02", "2024-01-04", 10.0, 18.0, 1.80),
        ("next_open", "next_open", "2024-01-03", "2024-01-05", 11.0, 20.0, 1.81),
    ],
)
def test_execution_semantics_matrix_matches_slot_and_broker_outputs(
    buy_timing: str,
    sell_timing: str,
    entry_date: str,
    exit_date: str,
    entry_price: float,
    exit_price: float,
    final_net_value: float,
) -> None:
    with _matrix_env(engine="slot", buy_timing=buy_timing, sell_timing=sell_timing):
        cfg = get_config(reload=True)
        policy = get_execution_policy(cfg)
        windows, missing, no_next_bar, suppressed = build_trade_windows_from_signals(
            _price_frame(),
            [pd.Timestamp("2024-01-02")],
            execution_policy=policy,
            stock_code="AAA.SZ",
            cfg=cfg,
        )

    assert missing == []
    assert no_next_bar == []
    assert suppressed == []
    assert len(windows) == 1
    row = windows.iloc[0]
    assert pd.Timestamp(row["entry_date"]).strftime("%Y-%m-%d") == entry_date
    assert pd.Timestamp(row["exit_date"]).strftime("%Y-%m-%d") == exit_date
    assert float(row["entry_price"]) == pytest.approx(entry_price)
    assert float(row["exit_price"]) == pytest.approx(exit_price)
    assert _slot_final_net_value(buy_timing=buy_timing, sell_timing=sell_timing) == pytest.approx(final_net_value)
    assert _broker_final_net_value(buy_timing=buy_timing, sell_timing=sell_timing) == pytest.approx(final_net_value)
