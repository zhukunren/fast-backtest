from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.metrics.engine_metrics import backtest_results
from core.execution_policy import ExecutionPolicy


def test_stop_loss_updates_equity_curve() -> None:
    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    df = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [100.0, 100.0, 100.0, 100.0],
            "close": [100.0, 100.0, 90.0, 100.0],
            "high": [100.0, 100.0, 100.0, 100.0],
            "low": [100.0, 100.0, 90.0, 100.0],
            "direction": ["buy", "", "", ""],
        }
    )
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    metrics, trades_df, equity_curve = backtest_results(
        df,
        execution_policy=policy,
        use_stop_loss=True,
    )
    assert "卖出原因" in trades_df.columns
    assert (trades_df["卖出原因"] == "stop_loss").any(), "expected stop_loss trade"
    # stop loss triggers on day index 2; position should be closed on that day
    assert equity_curve["position"].iloc[2] == 0
    expected_return = df["close"].iloc[2] / df["close"].iloc[1] - 1.0
    assert np.isclose(
        equity_curve["daily_return"].iloc[2],
        expected_return,
        atol=1e-12,
        rtol=0.0,
    )


def main() -> int:
    try:
        test_stop_loss_updates_equity_curve()
        print("[OK] stop_loss equity curve")
        return 0
    except AssertionError as exc:
        print(f"[FAIL] stop_loss equity curve: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
