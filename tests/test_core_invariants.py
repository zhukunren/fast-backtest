from __future__ import annotations

import pandas as pd
import pytest

from core.invariants import ensure_trade_date_normalized


pytestmark = pytest.mark.unit


def test_ensure_trade_date_normalized_checks_all_datetime_rows() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02 00:00:00", "2024-01-03 15:00:00"]),
            "value": [1, 2],
        }
    )

    out = ensure_trade_date_normalized(df)

    assert out["trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
