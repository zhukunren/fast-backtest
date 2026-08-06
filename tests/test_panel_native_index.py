from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import PricePanel
from core.exceptions import DataValidationError
from core.invariants import PANEL_SORTED_ATTR


def _panel_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"],
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-04", "2024-01-03", "2024-01-02", "2024-01-05"]
            ),
            "open": [10.0, 11.0, 20.0, 30.0, 31.0],
            "high": [11.0, 12.0, 21.0, 31.0, 32.0],
            "low": [9.0, 10.0, 19.0, 29.0, 30.0],
            "close": [10.5, 11.5, 20.5, 30.5, 31.5],
            "volume": [100.0, 110.0, 200.0, 300.0, 310.0],
        }
    )


def test_panel_index_builds_stock_and_date_views_without_cross_stock_next_rows() -> None:
    panel = PricePanel.from_frame(_panel_frame())
    index = panel.index

    assert index.row_count == 5
    assert index.stock_codes == ("AAA.SZ", "BBB.SZ", "CCC.SZ")
    assert index.stock_id_by_row.tolist() == [0, 0, 1, 2, 2]
    assert index.stock_offsets.tolist() == [0, 2, 3, 5]
    assert index.date_id_by_row.tolist() == [0, 2, 1, 0, 3]
    assert index.rows_by_date.tolist() == [0, 3, 2, 1, 4]
    assert index.date_offsets.tolist() == [0, 2, 3, 4, 5]
    assert index.next_row_by_row.tolist() == [1, -1, -1, 4, -1]
    assert index.date_rows(0).tolist() == [0, 3]
    assert index.stock_slice(2) == slice(3, 5)
    assert index.unique_trade_dates.tolist() == np.asarray(
        pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
        dtype="datetime64[ns]",
    ).tolist()

    for array in (
        index.stock_id_by_row,
        index.stock_offsets,
        index.trade_dates,
        index.date_id_by_row,
        index.rows_by_date,
        index.date_offsets,
        index.next_row_by_row,
        panel.stock_code_by_row,
        panel.columns["close"],
    ):
        assert array.flags.writeable is False


def test_quote_store_uses_position_lookup_and_same_stock_next_row() -> None:
    quotes = PricePanel.from_frame(_panel_frame()).quote_store()

    assert quotes.position("aaa.sz", "2024-01-04") == 1
    assert quotes.position("AAA.SZ", "2024-01-03") == -1
    assert quotes.next_rows(np.array([0, 1, 2, 3, 4])).tolist() == [1, -1, -1, 4, -1]
    assert quotes.stock_slice("CCC.SZ") == slice(3, 5)
    assert quotes.to_frame([0, 2], columns=["stock_code", "close"]).to_dict(
        orient="records"
    ) == [
        {"stock_code": "AAA.SZ", "close": 10.5},
        {"stock_code": "BBB.SZ", "close": 20.5},
    ]

    with pytest.raises(KeyError, match="unknown stock_code"):
        quotes.stock_slice("MISSING.SZ")
    with pytest.raises(DataValidationError, match="out of bounds"):
        quotes.next_rows(np.array([5]))


def test_panel_index_reuses_reader_normalization_marker_without_changing_contract() -> None:
    frame = _panel_frame()
    frame.attrs[PANEL_SORTED_ATTR] = True

    panel = PricePanel.from_frame(frame)

    assert panel.index.stock_codes == ("AAA.SZ", "BBB.SZ", "CCC.SZ")
    assert panel.index.stock_id_by_row.tolist() == [0, 0, 1, 2, 2]
    assert panel.index.next_row_by_row.tolist() == [1, -1, -1, 4, -1]


@pytest.mark.parametrize(
    "changes",
    [
        {"stock_code": ["BBB.SZ", "AAA.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]},
        {
            "trade_date": pd.to_datetime(
                ["2024-01-04", "2024-01-02", "2024-01-03", "2024-01-02", "2024-01-05"]
            )
        },
        {
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-02", "2024-01-03", "2024-01-02", "2024-01-05"]
            )
        },
    ],
)
def test_panel_index_rejects_noncanonical_stock_major_keys(changes) -> None:
    frame = _panel_frame().assign(**changes)
    with pytest.raises(DataValidationError):
        PricePanel.from_frame(frame)


def test_empty_panel_has_fully_readonly_indexes() -> None:
    panel = PricePanel.from_frame(
        pd.DataFrame(
            {
                "stock_code": pd.Series(dtype=str),
                "trade_date": pd.Series(dtype="datetime64[ns]"),
            }
        )
    )

    assert panel.row_count == 0
    assert panel.index.stock_offsets.tolist() == [0]
    assert panel.index.date_offsets.tolist() == [0]
    assert panel.index.date_id_by_row.flags.writeable is False
    assert panel.index.next_row_by_row.flags.writeable is False
