from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.panel_native import PricePanel
from core.dataframe_schema import normalize_price_frame
from core.exceptions import DataValidationError

pytestmark = pytest.mark.unit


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


def test_price_panel_rejects_duplicate_preprocessed_trade_dates():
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

    with pytest.raises(DataValidationError, match="duplicate"):
        PricePanel.from_frame(price_df)
