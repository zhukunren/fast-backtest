from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.segment import build_trade_windows_from_signals
from core.dataframe_schema import normalize_price_frame
from core.exceptions import DataValidationError, TradeSegmentError


pytestmark = pytest.mark.unit


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def test_normalize_price_frame_rejects_duplicate_trade_dates():
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.1, 10.2],
            "close": [10.0, 10.1, 10.2],
            "high": [10.0, 10.1, 10.2],
            "low": [10.0, 10.1, 10.2],
            "direction": ["buy", "", "sell"],
        }
    )

    with pytest.raises(DataValidationError, match="trade_date"):
        normalize_price_frame(df, stock_code="AAA.SZ", source="test")


def test_build_trade_windows_rejects_duplicate_preprocessed_trade_dates():
    price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.1, 10.2],
            "close": [10.0, 10.1, 10.2],
            "high": [10.0, 10.1, 10.2],
            "low": [10.0, 10.1, 10.2],
            "direction": ["buy", "", "sell"],
        }
    )

    with pytest.raises(TradeSegmentError, match="trade_date 存在重复值"):
        build_trade_windows_from_signals(
            price_df,
            [pd.Timestamp("2024-01-02")],
            execution_policy=_make_policy(),
            stock_code="AAA.SZ",
            preprocessed=True,
        )
