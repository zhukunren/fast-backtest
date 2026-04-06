import os
from pathlib import Path
import sys
from unittest.mock import patch

import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support import build_price_frame
from core.exceptions import DataValidationError
from data import market_data


def test_read_ohlcv_mysql_fallback_drops_stock_name_when_column_missing() -> None:
    calls: list[list[str]] = []

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        calls.append(list(columns or []))
        if columns and "stock_name" in columns:
            raise DataValidationError(
                "MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols=['stock_name']"
            )
        return _make_df()

    with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
        df = market_data.read_ohlcv_from_mysql("AAA.SZ", start_date="20240101", end_date="20240131")

    assert calls == [
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "vol"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    ]
    assert "stock_name" not in df.columns
    assert df["volume"].tolist() == [1000, 1200]


def test_build_ohlcv_mysql_probe_columns_preserves_stock_name_then_volume_fallback_order() -> None:
    assert market_data._build_ohlcv_mysql_probe_columns(
        ["trade_date", "stock_code", "open", "high", "low", "close"]
    ) == [
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "vol"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "vol"],
    ]


def test_build_ohlcv_keep_columns_preserves_base_then_optional_output_columns() -> None:
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02"],
            "stock_code": ["AAA.SZ"],
            "open": [10.0],
            "high": [10.5],
            "low": [9.8],
            "close": [10.2],
            "stock_name": ["AAA"],
            "volume": [1000],
            "vol": [1000],
        }
    )

    assert market_data._build_ohlcv_keep_columns(
        df,
        ["trade_date", "stock_code", "open", "high", "low", "close"],
    ) == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "stock_name",
        "volume",
        "vol",
    ]


def test_read_ohlcv_mysql_fallback_promotes_vol_alias_to_volume() -> None:
    calls: list[list[str]] = []

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        calls.append(list(columns or []))
        if columns and "volume" in columns:
            raise DataValidationError(
                "MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols=['volume']"
            )
        df = _make_df().rename(columns={"volume": "vol"})
        return df

    with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
        df = market_data.read_ohlcv_from_mysql("AAA.SZ", start_date="20240101", end_date="20240131")

    assert calls == [
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "vol"],
    ]
    assert df.columns.tolist() == ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "vol"]
    assert df["volume"].tolist() == [1000, 1200]
    assert df["vol"].tolist() == [1000, 1200]


def test_read_ohlcv_mysql_fallback_reraises_last_missing_column_error() -> None:
    calls: list[list[str]] = []

    def fake_read_daily(
        symbol_code: str,
        symbol_type: str = "stock",
        start_date: str | None = None,
        end_date: str | None = None,
        columns: list[str] | None = None,
        *,
        cfg=None,
    ) -> pd.DataFrame:
        calls.append(list(columns or []))
        raise DataValidationError(
            f"MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols={list(columns or [])!r}"
        )

    with patch("data.market_data.read_daily_from_mysql", side_effect=fake_read_daily):
        with pytest.raises(
            DataValidationError,
            match=r"wanted_cols=\['trade_date', 'stock_code', 'open', 'high', 'low', 'close', 'vol'\]",
        ):
            market_data.read_ohlcv_from_mysql(
                "AAA.SZ",
                start_date="20240101",
                end_date="20240131",
            )

    assert calls == [
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "stock_name", "vol"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        ["trade_date", "stock_code", "open", "high", "low", "close", "vol"],
    ]


def test_try_read_local_ohlcv_frame_reads_full_local_frame_then_applies_finalizer() -> None:
    local_df = pd.DataFrame({"trade_date": ["2024-01-02"], "stock_code": ["AAA.SZ"]})
    finalized = pd.DataFrame({"trade_date": ["2024-01-02"], "stock_code": ["AAA.SZ"], "close": [10.2]})
    base_cols = ["trade_date", "stock_code", "open", "high", "low", "close"]

    with patch("data.market_data._try_read_local_market_daily", return_value=local_df) as local_mock, patch(
        "data.market_data._finalize_ohlcv_frame",
        return_value=finalized,
    ) as finalize_mock:
        df = market_data._try_read_local_ohlcv_frame(
            "AAA.SZ",
            start_date="20240101",
            end_date="20240131",
            base_cols=base_cols,
        )

    assert df is finalized
    local_mock.assert_called_once_with(
        "AAA.SZ",
        start_date="20240101",
        end_date="20240131",
        columns=None,
    )
    finalize_mock.assert_called_once_with(local_df, base_cols)


def _make_df() -> pd.DataFrame:
    return build_price_frame(
        ["2024-01-02", "2024-01-03"],
        stock_code="AAA.SZ",
        open_=[10.0, 11.0],
        high=[10.5, 11.5],
        low=[9.8, 10.8],
        close=[10.2, 11.2],
        volume=[1000, 1200],
    )


def _fake_read_daily(
    symbol_code: str,
    symbol_type: str = "stock",
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    if columns and "stock_name" in columns:
        raise DataValidationError(
            "MySQL 查询列不存在: db='stock_data' table='AAA_SZ' wanted_cols=['stock_name']"
        )
    return _make_df()


def main() -> None:
    with patch("data.market_data.read_daily_from_mysql", side_effect=_fake_read_daily):
        df = market_data.read_ohlcv_from_mysql("AAA.SZ", start_date="20240101", end_date="20240131")

    if "stock_name" in df.columns:
        raise AssertionError("stock_name should be dropped when missing")
    for col in ("trade_date", "stock_code", "open", "high", "low", "close", "volume"):
        if col not in df.columns:
            raise AssertionError(f"missing column: {col}")

    print("[OK] read_ohlcv fallback")


def test_read_ohlcv_local_source_reads_once_without_column_probe() -> None:
    calls: list[dict[str, object]] = []

    def _fake_read_local(local_dir, symbol_code, *, start_date=None, end_date=None, columns=None):
        calls.append(
            {
                "local_dir": str(local_dir),
                "symbol_code": symbol_code,
                "start_date": start_date,
                "end_date": end_date,
                "columns": columns,
            }
        )
        return _make_df()

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(ROOT / "_pytest_tmp" / "fake_local_data")}, clear=False):
        with patch("data.market_data._read_local_daily", side_effect=_fake_read_local):
            df = market_data.read_ohlcv_from_mysql("AAA.SZ", start_date="20240101", end_date="20240131")

    assert len(calls) == 1
    assert calls[0]["symbol_code"] == "AAA.SZ"
    assert calls[0]["columns"] is None
    assert "stock_name" not in df.columns
    assert df["volume"].tolist() == [1000, 1200]


def test_read_ohlcv_local_source_promotes_vol_and_preserves_stock_name() -> None:
    local_df = _make_df().rename(columns={"volume": "vol"})
    local_df["stock_name"] = ["AAA", "AAA"]

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": str(ROOT / "_pytest_tmp" / "fake_local_data")}, clear=False):
        with patch("data.market_data._read_local_daily", return_value=local_df):
            df = market_data.read_ohlcv_from_mysql("AAA.SZ", start_date="20240101", end_date="20240131")

    assert df.columns.tolist() == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "stock_name",
        "volume",
        "vol",
    ]
    assert df["stock_name"].tolist() == ["AAA", "AAA"]
    assert df["volume"].tolist() == [1000, 1200]
    assert df["vol"].tolist() == [1000, 1200]


if __name__ == "__main__":
    main()
