from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from strategies.strategy_utils import apply_trade_state_machine
from backtest.net_value_processor import add_position_and_returns_close


def _build_prices() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=5, freq="D")
    return pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 11.0, 12.0, 13.0, 14.0],
            "close": [11.0, 12.0, 13.0, 14.0, 15.0],
        }
    )


def test_t1_shift_and_close_sell() -> bool:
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
    )

    if sell_trade[1]:
        print("[FAIL] sell should be shifted from day1 to day2")
        return False
    if not sell_trade[2]:
        print("[FAIL] sell should be on day2 after shift")
        return False

    df = df.copy()
    df["direction"] = np.select([sell_trade, buy_trade], ["sell", "buy"], default="")
    nv = add_position_and_returns_close(df)

    expected_day1 = df["close"].iloc[1] / df["open"].iloc[1] - 1.0
    expected_day2 = df["close"].iloc[2] / df["close"].iloc[1] - 1.0

    if not np.isclose(nv["daily_return"].iloc[1], expected_day1, atol=1e-12, rtol=0.0):
        print("[FAIL] day1 daily_return mismatch")
        return False
    if not np.isclose(nv["daily_return"].iloc[2], expected_day2, atol=1e-12, rtol=0.0):
        print("[FAIL] day2 daily_return mismatch")
        return False

    return True


def main() -> int:
    if test_t1_shift_and_close_sell():
        print("[OK] execution semantics")
        return 0
    print("[FAIL] execution semantics")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
