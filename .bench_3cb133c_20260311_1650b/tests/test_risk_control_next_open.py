from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.risk_control import apply_risk_control
from core.execution_policy import ExecutionPolicy


def test_risk_control_next_open_daily_return() -> None:
    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    df = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 10.0, 11.0, 11.0],
            "close": [10.0, 12.0, 13.0, 13.0],
            "direction": ["buy", "sell", "", ""],
        }
    )
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="next_open",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    out = apply_risk_control(
        df,
        execution_policy=policy,
        enable_nv=False,
        enable_dd=False,
        allow_intraday=False,
    )
    expected_entry = df["close"].iloc[1] / df["open"].iloc[1] - 1.0
    expected_exit = df["open"].iloc[2] / df["close"].iloc[1] - 1.0
    assert np.isclose(out["daily_return"].iloc[1], expected_entry, atol=1e-12, rtol=0.0)
    assert np.isclose(out["daily_return"].iloc[2], expected_exit, atol=1e-12, rtol=0.0)


def main() -> int:
    try:
        test_risk_control_next_open_daily_return()
        print("[OK] risk control next_open daily_return")
        return 0
    except AssertionError as exc:
        print(f"[FAIL] risk control next_open daily_return: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
