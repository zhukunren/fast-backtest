from __future__ import annotations

from dataclasses import replace
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.trade_state_machine import apply_trade_state_machine
from backtest.netvalue.positions import add_position_and_returns_close
from backtest.engine_metrics import build_daily_equity_curve, build_trades_from_signals
from config import get_config
from core.execution_policy import ExecutionPolicy


def _build_prices() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=5, freq="D")
    return pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 11.0, 12.0, 13.0, 14.0],
            "close": [11.0, 12.0, 13.0, 14.0, 15.0],
        }
    )


def _cfg_without_costs():
    cfg = get_config()
    return replace(
        cfg,
        transaction_cost=replace(
            cfg.transaction_cost,
            enable=False,
            commission_rate=0.0,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
        ),
    )


def test_t1_shift_and_close_sell() -> None:
    df = _build_prices()
    buy_raw = np.array([True, False, False, False, False])
    sell_raw = np.array([False, True, False, False, False])

    trade_dates = df["trade_date"].dt.strftime("%Y-%m-%d").to_numpy()
    buy_trade, sell_trade = apply_trade_state_machine(
        buy_raw,
        sell_raw,
        trade_dates=trade_dates,
        stock_code="TEST",
        print_on_shift=False,
        shift_t1_sell=True,
    )

    assert not sell_trade[1], "sell should be shifted from day1 to day2"
    assert sell_trade[2], "sell should be on day2 after shift"

    df = df.copy()
    df["direction"] = np.select([sell_trade, buy_trade], ["sell", "buy"], default="")
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    nv = add_position_and_returns_close(df, execution_policy=policy, cfg=_cfg_without_costs())

    expected_day1 = df["close"].iloc[1] / df["open"].iloc[1] - 1.0
    expected_day2 = df["close"].iloc[2] / df["close"].iloc[1] - 1.0

    assert np.isclose(
        nv["daily_return"].iloc[1],
        expected_day1,
        atol=1e-12,
        rtol=0.0,
    ), "day1 daily_return mismatch"
    assert np.isclose(
        nv["daily_return"].iloc[2],
        expected_day2,
        atol=1e-12,
        rtol=0.0,
    ), "day2 daily_return mismatch"


def test_t1_shift_avoids_same_day_conflict() -> None:
    buy_raw = np.array([True, False, True, False], dtype=bool)
    sell_raw = np.array([False, True, False, False], dtype=bool)
    buy_trade, sell_trade = apply_trade_state_machine(
        buy_raw,
        sell_raw,
        print_on_shift=False,
        shift_t1_sell=True,
    )
    # day2 被前一笔 T+1 卖出占用，不应再出现买入执行
    assert sell_trade[2], "shifted sell should execute on day2"
    assert not buy_trade[2], "day2 buy must be suppressed to avoid buy/sell conflict"


def test_signal_close_exit_same_day() -> None:
    dates = pd.date_range("2024-01-01", periods=6, freq="D")
    df = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 11.0, 12.0, 13.0, 14.0, 15.0],
            "close": [11.0, 12.0, 13.0, 14.0, 15.0, 16.0],
            "direction": ["buy", "", "", "sell", "", ""],
            "buy_signal": [True, False, False, False, False, False],
            "sell_signal": [False, False, False, True, False, False],
        }
    )
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    equity = build_daily_equity_curve(df, trades_df=pd.DataFrame(), execution_policy=policy)
    assert equity["position"].iloc[3] == 0, "signal_close should exit on sell day"
    assert equity["position"].iloc[2] == 1, "position should be held before sell day"


def test_shift_t1_ignored_for_next_open() -> None:
    dates = pd.date_range("2024-01-01", periods=5, freq="D")
    df = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 11.0, 12.0, 13.0, 14.0],
            "close": [11.0, 12.0, 13.0, 14.0, 15.0],
            "direction": ["buy", "sell", "", "", ""],
        }
    )
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="next_open",
        shift_t1_sell=True,
        allow_intraday=False,
    )
    trades = build_trades_from_signals(df, stock_code="TEST", execution_policy=policy)
    assert not trades.empty, "expected a trade to be generated"
    expected_exit = dates[2]
    got_exit = trades["卖出日"].iloc[0]
    assert pd.Timestamp(got_exit) == pd.Timestamp(expected_exit), "next_open should not double-shift sell"


def test_signal_close_entry_uses_signal_day_close_and_can_finalize_at_end() -> None:
    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    df = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 11.0, 12.0, 13.0],
            "close": [10.5, 11.5, 12.5, 13.5],
            "direction": ["", "buy", "", ""],
            "buy_signal": [False, True, False, False],
            "sell_signal": [False, False, False, False],
        }
    )
    policy = ExecutionPolicy(
        buy_timing="signal_close",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )

    trades = build_trades_from_signals(df, stock_code="TEST", execution_policy=policy)

    assert len(trades) == 1
    assert pd.Timestamp(trades["买入日"].iloc[0]) == pd.Timestamp(dates[1])
    assert np.isclose(float(trades["买入价"].iloc[0]), 11.5, atol=1e-12, rtol=0.0)
    assert pd.Timestamp(trades["卖出日"].iloc[0]) == pd.Timestamp(dates[-1])
    assert np.isclose(float(trades["卖出价"].iloc[0]), 13.5, atol=1e-12, rtol=0.0)


def main() -> int:
    try:
        test_t1_shift_and_close_sell()
        test_t1_shift_avoids_same_day_conflict()
        test_signal_close_exit_same_day()
        test_shift_t1_ignored_for_next_open()
        test_signal_close_entry_uses_signal_day_close_and_can_finalize_at_end()
        print("[OK] execution semantics")
        return 0
    except AssertionError as e:
        print(f"[FAIL] execution semantics: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

