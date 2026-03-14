from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_metrics import backtest_results, build_trades_from_signals
from backtest.netvalue.positions import add_position_and_returns_cash
from backtest.signal.precheck import precheck_tradable
from core.trade_state_machine import apply_trade_state_machine
from core.execution_policy import ExecutionPolicy
from core.global_store import MemoryStore
from config import get_config


def _price_df() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    return pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [11.0, 12.0, 13.0, 14.0],
            "low": [9.5, 10.5, 11.5, 12.5],
            "close": [10.5, 11.5, 12.5, 13.5],
            "volume": [1000.0, 1200.0, 1100.0, 1300.0],
        }
    )


def test_metrics_return_numeric() -> None:
    df = _price_df()
    df["direction"] = ["buy", "sell", "", ""]
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    metrics, _, _ = backtest_results(df, execution_policy=policy)
    assert not isinstance(metrics["累计收益率"], str), "metrics should keep numeric values"
    assert not isinstance(metrics["最大回撤"], str), "metrics should keep numeric values"


def test_same_day_buy_sell_roundtrips_on_signal_close() -> None:
    df = _price_df().iloc[:3].copy()
    df["direction"] = ["buy", "sell", ""]
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    out = add_position_and_returns_cash(
        df,
        initial_capital=100000.0,
        allow_intraday=False,
        execution_policy=policy,
        cfg=get_config(),
    )
    assert out["shares"].iloc[1] == 0, "signal_close should complete the same-day roundtrip on the sell day"
    assert out["shares"].iloc[2] == 0, "position should remain flat after the roundtrip closes"
    assert pd.notna(out["buy_price"].iloc[1]), "buy should still execute on the next-open row"
    assert pd.notna(out["sell_price"].iloc[1]), "signal_close should exit on the sell row close"
    assert float(out["trade_return"].iloc[1]) > 0.0, "same-day roundtrip should emit realized trade_return"


def test_forced_final_exit_reason_for_next_open() -> None:
    df = _price_df().iloc[:3].copy()
    df["direction"] = ["buy", "", ""]
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="next_open",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    trades = build_trades_from_signals(df, execution_policy=policy)
    assert not trades.empty, "expected a trade"
    assert trades["卖出原因"].iloc[0] == "forced_final_exit", "final exit should be marked as forced"


def test_shift_fail_fallback_to_same_day_sell() -> None:
    buy_raw = np.array([True, False], dtype=bool)
    sell_raw = np.array([False, True], dtype=bool)
    buy_trade, sell_trade = apply_trade_state_machine(
        buy_raw,
        sell_raw,
        print_on_shift=False,
        shift_t1_sell=True,
    )
    assert sell_trade[1], "shift fail should fallback to same-day sell"


def test_precheck_exception_keeps_signals() -> None:
    orig_precheck = os.environ.get("PRECHECK_TRADABLE_TOPN")
    orig_fast = os.environ.get("FAST_PIPELINE")
    os.environ["PRECHECK_TRADABLE_TOPN"] = "1"
    os.environ["FAST_PIPELINE"] = "1"
    get_config(reload=True)
    try:
        dates = pd.date_range("2024-01-01", periods=2, freq="D")
        df = pd.DataFrame(
            {
                "trade_date": dates[:1],
                "stock_code": ["000001"],
                "direction": ["buy"],
            }
        )
        store = MemoryStore()
        # Missing required columns to trigger precheck exception
        store.prices.stock_data_dict["000001"] = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["000001", "000001"],
                "close": [10.0, 10.5],
                "direction": ["", ""],
            }
        )
        out = precheck_tradable(df, store=store, cfg=get_config())
        assert len(out) == len(df), "precheck should keep signals on exception"
    finally:
        if orig_precheck is None:
            os.environ.pop("PRECHECK_TRADABLE_TOPN", None)
        else:
            os.environ["PRECHECK_TRADABLE_TOPN"] = orig_precheck
        if orig_fast is None:
            os.environ.pop("FAST_PIPELINE", None)
        else:
            os.environ["FAST_PIPELINE"] = orig_fast
        get_config(reload=True)


def main() -> int:
    try:
        test_metrics_return_numeric()
        test_same_day_buy_sell_roundtrips_on_signal_close()
        test_forced_final_exit_reason_for_next_open()
        test_shift_fail_fallback_to_same_day_sell()
        test_precheck_exception_keeps_signals()
        print("[OK] p0 regressions")
        return 0
    except AssertionError as e:
        print(f"[FAIL] p0 regressions: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
