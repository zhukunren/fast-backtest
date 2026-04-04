from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_one_stock import backtest_one_stock
from core.constants import DIRECTION_BUY


pytestmark = pytest.mark.unit


def _make_cfg():
    return SimpleNamespace(
        run=SimpleNamespace(
            fast_pipeline=True,
            quiet=True,
            check_trade_calendar=False,
            apply_timing_in_trade_function=False,
        ),
        backtest=SimpleNamespace(offset_days=0),
        strategy=SimpleNamespace(module="strategies.builtin.offline_smoke"),
    )


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _make_spec():
    return SimpleNamespace(sort_spec=[("score", False)])


def test_backtest_one_stock_skips_strategy_resolution_when_trade_func_is_callable():
    raw_price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.5],
            "high": [10.1, 10.6],
            "low": [9.9, 10.4],
            "close": [10.0, 10.5],
            "volume": [1000.0, 1200.0],
        }
    )
    processed_df = raw_price_df.copy()
    processed_df["direction"] = ["", DIRECTION_BUY]
    signal_payload = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["AAA.SZ"],
            "direction": [DIRECTION_BUY],
            "score": [1.0],
        }
    )

    def _trade_func(df):
        return df

    with patch("backtest.engine_one_stock.resolve_strategy", side_effect=AssertionError("should not resolve strategy")), patch(
        "backtest.engine_one_stock.resolve_trade_callable",
        side_effect=AssertionError("should not resolve callable"),
    ), patch(
        "backtest.engine_one_stock._read_price_df",
        return_value=(raw_price_df, 0.0),
    ), patch(
        "backtest.engine_one_stock._apply_trade_func_and_state_machine",
        return_value=(processed_df, 0.0, 0.0, {"shift": 0, "shift_fail": 0}, None),
    ), patch(
        "backtest.engine_one_stock._build_signal_payload",
        return_value=(signal_payload, signal_payload),
    ), patch(
        "backtest.engine_one_stock._write_signal_and_price_outputs",
    ), patch(
        "backtest.engine_one_stock.backtest_results",
        return_value=({"收益率": 0.1}, None, None),
    ):
        result = backtest_one_stock(
            stock_code="AAA.SZ",
            start_time="20240102",
            end_time="20240131",
            trade_func=_trade_func,
            execution_policy=_make_policy(),
            cfg=_make_cfg(),
            spec=_make_spec(),
        )

    assert result is not None
    assert result["stock_code"] == "AAA.SZ"
    assert result["代码"] == "AAA.SZ"
