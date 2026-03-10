from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_metrics import backtest_results
from backtest.state_machine import get_t1_stats, reset_t1_stats
from core.execution_policy import ExecutionPolicy


def _price_df() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=3, freq="D")
    return pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 11.0, 12.0],
            "high": [10.5, 11.5, 12.5],
            "low": [9.5, 10.5, 11.5],
            "close": [10.2, 11.2, 12.2],
            "volume": [1000.0, 1000.0, 1000.0],
        }
    )


def test_benchmark_close_to_close() -> None:
    df = _price_df()
    df["direction"] = ["", "", ""]
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    metrics, _, _ = backtest_results(df, execution_policy=policy)
    expected = df["close"].iloc[-1] / df["close"].iloc[0] - 1
    got = metrics["同期标的涨跌幅"]
    assert abs(got - expected) < 1e-12, "benchmark return should be close-to-close"


def test_t1_stats_not_doubled_in_backtest_results() -> None:
    orig = os.environ.get("T1_LOG_AGG")
    os.environ["T1_LOG_AGG"] = "1"
    reset_t1_stats()
    try:
        df = _price_df()
        df["direction"] = ["buy", "sell", ""]
        policy = ExecutionPolicy(
            buy_timing="next_open",
            sell_timing="signal_close",
            shift_t1_sell=True,
            allow_intraday=False,
        )
        backtest_results(df, execution_policy=policy)
        stats = get_t1_stats(clear=True)
        assert stats.get("shift", 0) == 1, "T+1 shift stats should be counted once"
    finally:
        if orig is None:
            os.environ.pop("T1_LOG_AGG", None)
        else:
            os.environ["T1_LOG_AGG"] = orig
        reset_t1_stats()


def main() -> int:
    try:
        test_benchmark_close_to_close()
        test_t1_stats_not_doubled_in_backtest_results()
        print("[OK] p1 regressions")
        return 0
    except AssertionError as e:
        print(f"[FAIL] p1 regressions: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
