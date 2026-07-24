from __future__ import annotations

import pandas as pd
import pytest

from backtest.engine_batch_worker import _compact_batch_price_payload


pytestmark = pytest.mark.unit


def test_compact_batch_price_payload_keeps_previous_bar_for_signal_close_limits() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-01", periods=3, freq="D"),
            "stock_code": ["000001.SZ"] * 3,
            "open": [10.0, 10.5, 11.0],
            "close": [10.0, 10.8, 11.2],
            "direction": ["", "buy", ""],
        }
    )

    out = _compact_batch_price_payload(df)

    assert out is not None
    assert out["trade_date"].tolist() == [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]


def test_compact_batch_price_payload_anchors_on_buy_signal_before_direction() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-01", periods=4, freq="D"),
            "stock_code": ["000001.SZ"] * 4,
            "open": [10.0, 10.5, 11.0, 11.5],
            "close": [10.0, 10.8, 11.2, 11.4],
            "direction": ["", "sell", "", "buy"],
            "buy_signal": [False, True, False, True],
        }
    )

    out = _compact_batch_price_payload(df)

    assert out is not None
    assert out["trade_date"].tolist() == [
        pd.Timestamp("2024-01-01"),
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
    ]
