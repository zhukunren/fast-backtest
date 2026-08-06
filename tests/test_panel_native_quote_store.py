from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core.exceptions import DataValidationError
from tests_support.panel_native_fixtures import make_quote_store


pytestmark = pytest.mark.unit


def _quotes():
    return make_quote_store(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(
                        ["2024-01-02", "2024-01-04", "2024-01-05"]
                    ),
                    "open": [10.0, 10.4, 10.5],
                    "high": [10.2, 10.6, 10.7],
                    "low": [9.9, 10.3, 10.4],
                    "close": [10.1, 10.5, 10.6],
                    "volume": [100.0, 110.0, 120.0],
                }
            ),
            "BBB.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-03", "2024-01-05"]),
                    "open": [20.0, 20.5],
                    "high": [20.2, 20.7],
                    "low": [19.9, 20.4],
                    "close": [20.1, 20.6],
                    "volume": [200.0, 210.0],
                }
            ),
        }
    )


def test_quote_store_lookup_truth_table_preserves_stock_boundaries() -> None:
    quotes = _quotes()

    assert quotes.stock_codes == ("AAA.SZ", "BBB.SZ")
    assert quotes.stock_id(" aaa.sz ") == 0
    assert quotes.stock_id("BBB.SZ") == 1
    assert quotes.position("AAA.SZ", "2024-01-02") == 0
    assert quotes.position("AAA.SZ", "2024-01-03") == -1
    assert quotes.position("AAA.SZ", "2024-01-05 15:00:00") == 2
    assert quotes.position("BBB.SZ", "2024-01-03") == 3
    assert quotes.next_rows(np.arange(5, dtype=np.int64)).tolist() == [1, 2, -1, 4, -1]
    assert quotes.next_rows(np.array([2, 4], dtype=np.int64)).tolist() == [-1, -1]
    with pytest.raises(KeyError, match="unknown stock_code"):
        quotes.stock_id("CCC.SZ")


@pytest.mark.parametrize(
    "rows",
    [
        np.array([-1], dtype=np.int64),
        np.array([5], dtype=np.int64),
        np.array([[0]], dtype=np.int64),
    ],
)
def test_quote_store_rejects_invalid_positional_queries(rows: np.ndarray) -> None:
    quotes = _quotes()
    with pytest.raises(DataValidationError):
        quotes.next_rows(rows)
    with pytest.raises(DataValidationError):
        quotes.to_frame(rows)


def test_quote_store_projection_is_narrow_ordered_and_does_not_mutate_storage() -> None:
    quotes = _quotes()
    close = quotes.column("close")
    assert close.flags.writeable is False

    projected = quotes.to_frame(
        np.array([4, 0, 3], dtype=np.int64),
        columns=("trade_date", "stock_code", "close"),
    )
    assert projected["stock_code"].tolist() == ["BBB.SZ", "AAA.SZ", "BBB.SZ"]
    assert projected["close"].tolist() == [20.6, 10.1, 20.1]
    projected.loc[0, "close"] = -1.0
    assert float(quotes.column("close")[4]) == 20.6

    with pytest.raises(KeyError, match="unknown quote columns"):
        quotes.to_frame(columns=("missing",))
