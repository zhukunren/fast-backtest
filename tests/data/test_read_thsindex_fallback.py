from unittest.mock import patch

import pandas as pd
import pytest

from data import market_data

pytestmark = pytest.mark.unit


def test_finalize_thsindex_daily_frame_normalizes_code_and_promotes_volume() -> None:
    df = market_data._finalize_ths_index_daily_frame(
        pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02"]), "ts_code": ["883300.TI"], "close": [10.6], "vol": [1000]}
        ),
        ["trade_date", "ths_index_code", "close", "volume"],
    )

    assert df.columns.tolist() == ["trade_date", "ths_index_code", "close", "volume"]
    assert df["ths_index_code"].tolist() == ["883300.TI"]
    assert df["volume"].tolist() == [1000]


def test_try_read_local_thsindex_daily_reads_full_local_frame_then_applies_finalizer() -> None:
    local_df = pd.DataFrame({"trade_date": ["2024-01-02"], "stock_code": ["883300.TI"]})
    finalized = pd.DataFrame({"trade_date": ["2024-01-02"], "ths_index_code": ["883300.TI"]})

    with (
        patch("data.market_data._try_read_local_market_daily", return_value=local_df) as local_mock,
        patch("data.market_data._finalize_ths_index_daily_frame", return_value=finalized) as finalize_mock,
    ):
        cfg = object()
        df = market_data._try_read_local_thsindex_daily(
            "883300.TI", start_date="20240101", end_date="20240131", columns=["trade_date", "ths_index_code"], cfg=cfg
        )

    assert df is finalized
    local_mock.assert_called_once_with("883300.TI", start_date="20240101", end_date="20240131", columns=None, cfg=cfg)
    finalize_mock.assert_called_once_with(local_df, ["trade_date", "ths_index_code"])
