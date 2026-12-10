from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from data import market_data, market_data_frames

pytestmark = pytest.mark.unit


def test_finalize_daily_frame_normalizes_ts_code_and_promotes_volume() -> None:
    df = market_data_frames._finalize_daily_frame(
        pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02"]), "ts_code": ["AAA.SZ"], "close": [10.5], "vol": [1234]}
        )
    )

    assert df.columns.tolist() == ["trade_date", "stock_code", "close", "vol", "volume"]
    assert df["stock_code"].tolist() == ["AAA.SZ"]
    assert df["volume"].tolist() == [1234]


def test_ensure_trade_date_requested_prepends_only_when_missing() -> None:
    assert market_data_frames._ensure_trade_date_requested(["close", "ts_code"]) == ["trade_date", "close", "ts_code"]
    assert market_data_frames._ensure_trade_date_requested(["trade_date", "close"]) == ["trade_date", "close"]


def test_clean_requested_columns_strips_and_filters_blank_entries() -> None:
    assert market_data_frames._clean_requested_columns([" close ", "", None, " ts_code "]) == ["close", "ts_code"]


def test_try_read_local_market_daily_returns_none_without_local_dir() -> None:
    with (
        patch("data.market_data._get_local_data_dir", return_value=None),
        patch("data.market_data._read_local_daily") as read_local_mock,
    ):
        df = market_data._try_read_local_market_daily(
            "AAA.SZ", start_date="20240101", end_date="20240131", columns=["close"]
        )

    assert df is None
    read_local_mock.assert_not_called()


def test_try_read_local_market_daily_forwards_symbol_window_and_columns() -> None:
    expected = pd.DataFrame({"trade_date": ["20240102"], "close": [10.5]})

    with (
        patch("data.market_data._get_local_data_dir", return_value=Path("D:/sample")),
        patch("data.market_data._read_local_daily", return_value=expected) as read_local_mock,
    ):
        df = market_data._try_read_local_market_daily(
            "AAA.SZ", start_date="20240101", end_date="20240131", columns=["close"]
        )

    assert df is expected
    read_local_mock.assert_called_once_with(
        Path("D:/sample"), "AAA.SZ", start_date="20240101", end_date="20240131", columns=["close"]
    )
